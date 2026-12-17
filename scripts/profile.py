"""Publish today's live Mo City blog card once. Only approved images are eligible."""
import datetime as dt
import json
import os
import re
import time
from html import unescape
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
    with urlopen(SITE + path, timeout=20) as response:
        if response.url.removesuffix('.html') != SITE + path:
            raise ValueError('Unexpected article redirect')
        return response.read().decode()

def duplicate(post, path, summary):
    url = urlsplit(post.get('callToAction', {}).get('url', ''))
    return (url.hostname == 'mocitygutters.com' and url.path.removesuffix('.html') == path) or post.get('summary') == summary

def main():
    today = dt.datetime.now(ZoneInfo('America/Chicago')).date()
    item = article(live('/blog/'), today)
    if not item:
        raise SystemExit('No current article found. Check blog deployment.')
    path, title, summary = item
    if clean(re.search(r'<h1\b[^>]*>(.*?)</h1>', live(path), re.S)[1]) != title:
        raise ValueError('Live article title mismatch')
    parent = os.environ['GBP_PARENT']
    if not re.fullmatch(r'accounts/\d+/locations/\d+', parent):
        raise ValueError('Set a verified account and location')
    data = {k: os.environ['GBP_' + k.upper()] for k in ('client_id','client_secret','refresh_token')}
    token = api('https://oauth2.googleapis.com/token', urlencode(dict(data, grant_type='refresh_token')).encode())['access_token']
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
    payload = dict(languageCode='en-US', topicType='STANDARD', summary=summary,
                   callToAction=dict(actionType='LEARN_MORE', url=SITE + path))
    photo = PHOTOS.get(path.split('/')[-1])
    if photo and re.fullmatch(r'/images/[\w/-]+\.(jpg|jpeg|png)', photo, re.I):
        payload['media'] = [dict(mediaFormat='PHOTO', sourceUrl=SITE + photo)]
    name = api(url, payload, token)['name']
    if not name.startswith(parent + '/localPosts/'):
        raise ValueError('Unexpected post identifier')
    for _ in range(10):
        post = api(base + name, token=token)
        if post.get('state') == 'LIVE' and post.get('callToAction', {}).get('url') == SITE + path:
            print('Verified live:', SITE + path)
            return
        if post.get('state') == 'REJECTED':
            break
        time.sleep(10)
    raise SystemExit('Submitted, check Google status before any retry')

if __name__ == '__main__':
    main()
