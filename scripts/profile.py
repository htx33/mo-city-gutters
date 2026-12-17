"""Publish today's live Mo City blog card once. Only approved images are eligible."""
import datetime as dt
import json
import os
import re
import time
from html import unescape
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from zoneinfo import ZoneInfo

SITE = 'https://mocitygutters.com'
# Map article slugs to permission-cleared project photo paths under /images/.
PHOTOS = {}

def clean(value):
    return ' '.join(unescape(re.sub('<[^>]+>', '', value)).split())

def article(index, today):
    for card in re.findall(r'<a\b[^>]*class="post-card".*?</a>', index, re.S):
        path = re.search(r'href="(/blog/[\w-]+)(?:\.html)?"', card)
        date = re.search(r'class="date">(.*?)<', card)
        if not path or not date:
            continue
        if dt.datetime.strptime(clean(date[1]), '%B %d, %Y').date() != today:
            continue
        title = clean(re.search(r'<h2>(.*?)</h2>', card, re.S)[1])
        intro = clean(re.search(r'<p>(.*?)</p>', card, re.S)[1])
        summary = f'{title}\n\n{intro}\n\nRead the latest guide from Mo City Gutters and Remodeling for Missouri City, Sugar Land and the Houston area.'
        if len(summary) > 1500 or re.search(r'\$|%|\b(?:dollars?|discount|free|off|sale)\b|https?://|(?:\d\D*){10}', summary, re.I):
            raise ValueError('Review commercial or contact details before posting')
        return path[1], title, summary
    return None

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

def live(path):
    with urlopen(Request(SITE + path, headers={'User-Agent': 'MoCityGuttersPublisher/1.0 (+https://mocitygutters.com/)'}), timeout=20) as response:
        if response.url.removesuffix('.html') != SITE + path:
            raise ValueError('Unexpected article redirect')
        return response.read().decode()

def duplicate(post, path, summary):
    url = urlsplit(post.get('callToAction', {}).get('url', ''))
    return (bool(path) and url.hostname == 'mocitygutters.com' and url.path.removesuffix('.html') == path) or post.get('summary') == summary

def main():
    today = dt.datetime.now(ZoneInfo('America/Chicago')).date()
    item = None
    if os.getenv('GITHUB_EVENT_NAME') != 'push':
        try:
            item = article(live('/blog/'), today)
            if item and clean(re.search(r'<h1\b[^>]*>(.*?)</h1>', live(item[0]), re.S)[1]) != item[1]:
                item = None
        except (OSError, ValueError, AttributeError, IndexError):
            print('Optional blog link unavailable')
            item = None
    if item:
        path, title, summary = item
    else:
        path = ''
        tips = [
            'After a Houston downpour, take a look at the ground below each downspout. A small trench or a muddy splash mark can show where runoff is washing away soil. Mo City Gutters and Remodeling can help Missouri City homeowners check where that water goes.',
            'Does water spill over just one gutter corner during heavy rain? Debris, a low spot or a roof valley can concentrate flow there. Tell our Missouri City team which corner overflows and when it happens so we can check the cause.',
            'Sugar Land homeowners, look for peeling paint or dark streaks along the fascia behind your gutters. Those marks can point to water getting behind the gutter. Our team checks both the gutter and the wood supporting it.',
            'A downspout can look clear at the top while leaves collect in the elbow. If water barely reaches the outlet during Houston rain, Mo City Gutters and Remodeling can check the full route from the roofline to the yard.',
            'Live near mature trees in Missouri City? Even with gutter guards, leaves can collect where roof valleys meet the gutter. A ground-level look after a windy day can help you spot buildup before the next storm.',
            'Planning seamless gutters in Fort Bend County? Roof shape and the number of downspouts both affect how much water each section needs to carry. Our team can walk you through the options for your home.'
        ]
        summary = tips[0] if os.getenv('GITHUB_EVENT_NAME') == 'push' else tips[(today.toordinal() // 7 * 2 + int(today.weekday() == 3)) % len(tips)]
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
            if duplicate(post, path, summary):
                print('Already submitted:', post.get('state'))
                if post.get('state') != 'LIVE':
                    raise SystemExit('Review existing post')
                return
        if not result.get('nextPageToken'):
            break
        query = {'pageToken': result['nextPageToken']}
    payload = dict(languageCode='en-US', topicType='STANDARD', summary=summary)
    if path:
        payload['callToAction'] = dict(actionType='LEARN_MORE', url=SITE + path)
    photo = PHOTOS.get(path.split('/')[-1])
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
            break
        time.sleep(10)
    raise SystemExit('Submitted, check Google status before any retry')

if __name__ == '__main__':
    main()
