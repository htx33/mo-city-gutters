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
# Monday illustrations and Wednesday photos from the public project gallery.
PHOTOS = {
    "guards": "/images/profile/guards.jpg",
    "brick": "/images/gallery-web/gutter-installation-brick-home.jpg",
    "barrel": "/images/profile/barrel.jpg",
    "downspout": "/images/gallery-web/side-run-seamless-gutter-downspout.jpg",
    "garden": "/images/profile/garden.jpg",
    "garage": "/images/gallery-web/new-seamless-gutters-garage-front.jpg",
    "sag": "/images/profile/sag.jpg",
    "ranch": "/images/gallery-web/white-seamless-gutters-ranch-home.jpg",
    "outlet": "/images/profile/outlet.jpg",
    "color": "/images/gallery-web/gutter-color-swatches-brick.jpg",
    "fascia": "/images/profile/fascia.jpg",
    "patio": "/images/gallery-web/covered-patio-gutter-installation.jpg"
}
POSTS = [
    ('guards', 'benefits-of-leaf-guards', 'Pine needles and broad oak leaves collect differently. When you request a gutter guard estimate, tell us what lands on your roof so we can explain which screen options fit your trees.'),
    ("brick", "benefits-of-leaf-guards", "Here’s a look at a gutter run on a brick home from our gallery. With trees this close to the roof, we also look at where leaves collect and whether screens would help."),
    ('barrel', 'rain-barrel-overflow-houston', 'Where does the next gallon go once your rain barrel fills up? Check whether the overflow ends beside the slab. We can review the downspout layout with you.'),
    ("downspout", "professional-gutter-installation-protect-your-home", "The downspout is part of the plan from day one. On a side wall like this, we look at where the water will land and how much room there is beside the house."),
    ('garden', '', 'Fresh mulch washing onto the driveway? Look for a concentrated stream at the roof edge or a downspout aimed into the bed. We can help keep runoff away from your landscaping.'),
    ("garage", "professional-gutter-installation-protect-your-home", "The gutter above this garage follows the trim line. When planning a garage installation, we also check where the downspout can empty without sending water across the driveway."),
    ('sag', 'gutter-maintenance-guide', 'A dip in a straight gutter run can trap water long after rain stops. From the ground, look along the roofline for a low section. Our team can check the hangers and pitch.'),
    ("ranch", "professional-gutter-installation-protect-your-home", "White seamless gutters on a single-story home from our project gallery. A long roofline gives us room to plan the slope and outlet positions together."),
    ('outlet', 'gutter-maintenance-guide', 'After a downpour, look below each downspout. A muddy splash mark or a small trench can show where runoff is washing away soil. We can help redirect that water away from your home.'),
    ("color", "", "Choosing a gutter finish? We hold samples against the brick in daylight so you can compare them with your trim before deciding."),
    ('fascia', 'roof-fascia-water-damage', 'Peeling paint behind a gutter can be a clue that water is reaching the fascia. When we inspect a loose gutter, we check the board supporting it, too.'),
    ("patio", "professional-gutter-installation-protect-your-home", "A covered patio adds a new roof edge to manage. We plan the gutter and downspout together so rainwater has a route away from your seating area."),
]
AREAS = ['Missouri City', 'Sugar Land', 'Pearland', 'Fort Bend County', 'Houston']

def profile_post(today):
    week = (today - dt.date(2026, 12, 21)).days // 7
    number = 2 * week + int(today.weekday() >= 2)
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
