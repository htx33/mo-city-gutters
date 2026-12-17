"""Publish independent local Business Profile posts with optional related reading."""
import datetime as dt
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, HTTPRedirectHandler, build_opener
from zoneinfo import ZoneInfo

SITE = 'https://mocitygutters.com'
# Only add permission-cleared project photos under /images/, keyed by topic.
PHOTOS = {}
POSTS = [
    ('outlet', 'gutter-maintenance-guide', 'After a downpour, look below each downspout. A muddy splash mark or a small trench can show where runoff is washing away soil. We can help redirect that water away from your home.'),
    ('corner', 'gutter-overflow-one-corner', 'Does water spill over just one corner? A roof valley can send several streams into the same spot. Tell us which corner overflows and we’ll check the slope, outlet and flow into that section.'),
    ('fascia', 'roof-fascia-water-damage', 'Peeling paint behind a gutter can be a clue that water is reaching the fascia. When we inspect a loose gutter, we check the board supporting it, too.'),
    ('elbow', 'importance-of-regular-gutter-cleanings', 'A downspout can look clear at the top while leaves collect in the elbow. If only a trickle comes out during heavy rain, ask us to check the full route to the yard.'),
    ('guards', 'benefits-of-leaf-guards', 'Pine needles and broad oak leaves collect differently. When you request a gutter guard estimate, tell us what lands on your roof so we can explain which screen options fit your trees.'),
    ('installation', 'professional-gutter-installation-protect-your-home', 'Choosing between 5-inch and 6-inch seamless gutters? Roof shape and downspout placement matter, too. Our team can walk the property with you and explain the layout.'),
    ('barrel', 'rain-barrel-overflow-houston', 'Where does the next gallon go once your rain barrel fills up? Check whether the overflow ends beside the slab. We can review the downspout layout with you.'),
    ('porch', '', 'Seeing a curtain of water across the front steps every time it rains? A short gutter run above the entrance may help. We’ll check where the outlet can drain without crossing the walkway.'),
    ('seams', '', 'A drip at the same joint after every shower deserves a closer look. We can assess the connection and explain whether a local repair makes sense.'),
    ('patio', '', 'Adding a covered patio changes where rain lands. Before the next storm, check whether the new roof drains onto the seating area or against the house. Ask us about a gutter layout for the addition.'),
    ('garden', '', 'Fresh mulch washing onto the driveway? Look for a concentrated stream at the roof edge or a downspout aimed into the bed. We can help keep runoff away from your landscaping.'),
    ('sag', 'gutter-maintenance-guide', 'A dip in a straight gutter run can trap water long after rain stops. From the ground, look along the roofline for a low section. Our team can check the hangers and pitch.'),
]
AREAS = ['Missouri City', 'Sugar Land', 'Pearland', 'Fort Bend County', 'Houston']

def profile_post(today):
    if os.getenv('GBP_FEATURE') == 'fascia-dec17':
        return 'fascia', '/blog/roof-fascia-water-damage', "Is a gutter pulling away from the roofline? Before adding another screw, check what’s behind it. If the fascia board has softened from water damage, a new fastener may pull loose again.\n\nMo City Gutters and Remodeling checks the gutter, hangers and fascia together. If you’re in Missouri City or Sugar Land, send us a photo taken from the ground to get started."
    slot = (today - dt.date(2026, 12, 17)).days
    number = 2 * (slot // 7) + int(slot % 7 >= 5)
    topic, slug, copy = POSTS[number % len(POSTS)]
    area = AREAS[(number // len(POSTS) + number) % len(AREAS)]
    summary = f'{copy}\n\nMo City Gutters and Remodeling • Serving {area}, TX'
    return topic, '/blog/' + slug if slug else '', summary

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def api(url, data=None, token=None):
    headers = {}
    if token:
        headers['Authorization'] = 'Bearer ' + token
        if data is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(data).encode()
    with build_opener(NoRedirect).open(Request(url, data, headers), timeout=20) as response:
        return json.load(response)

def main():
    today = dt.datetime.now(ZoneInfo('America/Chicago')).date()
    topic, path, summary = profile_post(today)
    parent = os.environ['GBP_PARENT']
    if not re.fullmatch(r'accounts/\d+/locations/\d+', parent):
        raise ValueError('Set a verified account and location')
    data = {k: os.environ['GBP_' + k.upper()].strip().strip(',').strip().strip(chr(34)+chr(39)) for k in ('client_id','client_secret','refresh_token')}
    if not data['client_id'].startswith('449201593179-') or not data['client_id'].endswith('.apps.googleusercontent.com'):
        raise SystemExit('Check GBP_CLIENT_ID for the configured project')
    if not data['client_secret'].startswith('GOCSPX-'):
        raise SystemExit('Check GBP_CLIENT_SECRET format')
    try:
        token = api('https://oauth2.googleapis.com/token', urlencode(dict(data, grant_type='refresh_token')).encode())['access_token']
    except HTTPError as error:
        reason = json.load(error).get('error')
        if reason in ('invalid_client', 'invalid_grant', 'unauthorized_client'):
            raise SystemExit('OAuth failed: ' + reason) from None
        raise SystemExit('OAuth failed: unexpected response') from None
    location = api('https://mybusinessbusinessinformation.googleapis.com/v1/' + parent.split('/',2)[2] + '?readMask=title', token=token)
    if 'mo city gutters' not in location['title'].lower():
        raise ValueError('Unexpected business')
    base = 'https://mybusiness.googleapis.com/v4/'
    url = base + parent + '/localPosts'
    query = {}
    while True:
        result = api(url + '?' + urlencode(query), token=token)
        for post in result.get('localPosts', []):
            if post.get('summary') == summary and (not post.get('createTime') or
                    dt.datetime.fromisoformat(post['createTime'].replace('Z', '+00:00')).date() >= today - dt.timedelta(days=90)):
                print('Already submitted:', post.get('state'))
                if post.get('state') == 'PROCESSING':
                    print('::warning::Existing post is pending Google review')
                    return
                if post.get('state') != 'LIVE':
                    raise SystemExit('Review existing post')
                return
        if not result.get('nextPageToken'):
            break
        query = {'pageToken': result['nextPageToken']}
    payload = dict(languageCode='en-US', topicType='STANDARD', summary=summary)
    if path:
        payload['callToAction'] = dict(actionType='LEARN_MORE', url=SITE + path)
    photo = PHOTOS.get(topic)
    if photo and re.fullmatch(r'/images/[\w/-]+\.(jpg|jpeg|png)', photo, re.I):
        payload['media'] = [dict(mediaFormat='PHOTO', sourceUrl=SITE + photo)]
    name = api(url, payload, token)['name']
    if not name.startswith(parent + '/localPosts/'):
        raise ValueError('Unexpected post identifier')
    for _ in range(10):
        post = api(base + name, token=token)
        if post.get('state') == 'LIVE' and post.get('summary') == summary and (not path or post.get('callToAction', {}).get('url') == SITE + path):
            print('Verified live:', SITE + path if path else 'standalone tip')
            return
        if post.get('state') == 'REJECTED':
            raise SystemExit('Google rejected this post')
        time.sleep(10)
    if post.get('state') == 'PROCESSING':
        print('::warning::Submitted once. Google review pending. See the status workflow for follow-up.')
        return
    raise SystemExit('Submitted, check Google status before any retry')

if __name__ == '__main__':
    main()
