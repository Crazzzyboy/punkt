"""Pinned statutory evidence and bounded, local-only article retrieval for the TK RF."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import quote
from zoneinfo import ZoneInfo

OFFICIAL_BASE = 'http://actual.pravo.gov.ru:8000/api/ebpi/'
DOCUMENT_ID = '03bdee8f44a71247d7ba3342484326dbc3fa292d3caae9f88ada4b1ee38c20d9'
SECONDARY_URL = 'https://www.kontur-extern.ru/info/normativ/document/1/508043-trudovoy-kodeks-rossiyskoy-federatsii'
INVENTORY_URL = 'https://www.consultant.ru/document/cons_doc_LAW_34683/'
_ROOT_DATA_PATH = Path(__file__).resolve().parents[1] / 'data/legal/tk_corpus.json'
DEFAULT_PATH = _ROOT_DATA_PATH if _ROOT_DATA_PATH.exists() else Path(__file__).resolve().parent / 'resources/legal/tk_corpus.json'
MAX_SOURCE_BYTES = 8_000_000
ARTICLE = re.compile(r'^Статья\s+(\d+(?:\.\d+)*(?:-\d+)?)(?=\.|\s|$)')


def _clean(value):
    return ' '.join(value.replace('\u00ad', '').split())


class _Blocks(HTMLParser):
    def __init__(self, kind):
        super().__init__(convert_charrefs=True)
        self.kind, self.blocks, self.current, self.stack = kind, [], None, []
        self.suppressed = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get('class', '').split())
        suppress = tag in {'script', 'style'} or bool(classes & ({'mark', 'markx'} if self.kind == 'official' else {'dt-r', 'dt-rc'}))
        # HTML void elements have no matching end tag.
        if tag not in {'input', 'meta', 'link', 'br', 'img', 'hr'}:
            self.stack.append((tag, suppress))
            self.suppressed += suppress
        if self.kind == 'official' and tag == 'span' and 'W9' in classes and self.current is not None:
            self.current['parts'].append('.')
        if (self.kind == 'official' and tag == 'p') or (self.kind == 'secondary' and tag in {'h3', 'p'}) or (self.kind == 'inventory' and tag == 'a'):
            self.current = {'tag': tag, 'classes': classes, 'anchor': attrs.get('id'), 'href': attrs.get('href'), 'parts': [], 'raw_parts': []}
        if self.current is not None and tag == 'a' and attrs.get('name') and not self.current['anchor']:
            self.current['anchor'] = attrs['name']

    def handle_endtag(self, tag):
        if self.current is not None and tag == self.current['tag']:
            block = self.current
            block['text'] = _clean(''.join(block.pop('parts')))
            block['raw_text'] = _clean(''.join(block.pop('raw_parts')))
            self.blocks.append(block)
            self.current = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                self.suppressed -= sum(x[1] for x in self.stack[i:])
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.current is not None:
            self.current['raw_parts'].append(data)
            if not self.suppressed:
                self.current['parts'].append(data)


def _parse_html(raw, kind):
    if not isinstance(raw, str) or len(raw.encode('utf-8')) > MAX_SOURCE_BYTES:
        raise ValueError('statutory_source_size')
    parser = _Blocks(kind)
    parser.feed(raw)
    return parser.blocks


def parse_official_html(raw):
    """Extract normative paragraphs; bank amendment annotations are kept out of quotes."""
    articles, current = [], None
    for block in _parse_html(raw, 'official'):
        text, classes = block['text'], block['classes']
        match = ARTICLE.match(text) if 'H' in classes else None
        if match:
            current = {'article': match[1], 'title': text, 'anchor': block['anchor'], 'paragraphs': [], 'repealed': False}
            articles.append(current)
        elif current is not None and re.match(r'^\(?Статья утратила силу\b', block['raw_text']) and not text:
            current['repealed'] = True
        elif classes & {'H', 'T', 'Y'} and text:
            current = None
        elif current is not None and text:
            application = re.search(r'применяются по (\d{1,2}) (\w+) (\d{4}) года включительно', block['raw_text'])
            if application:
                months = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()
                if application[2] in months:
                    current['applicability_until'] = date(int(application[3]), months.index(application[2]) + 1, int(application[1])).isoformat()
            if not classes & {'A', 'P', 'I'} and not re.fullmatch(r'\d+(?:[.\-]\d+)*[).]?', text):
                current['paragraphs'].append(text)
    for item in articles:
        item['text'] = '\n'.join(item['paragraphs'])
    return articles


def _as_date(value=None):
    if value is None:
        return datetime.now(ZoneInfo('Europe/Moscow')).date()
    if isinstance(value, datetime):
        return value.astimezone(ZoneInfo('Europe/Moscow')).date()
    return value if isinstance(value, date) else date.fromisoformat(value)


def corpus_status(corpus, as_of=None):
    """Source-reported legal edition applicability, separate from transport authenticity."""
    today = _as_date(as_of)
    source = corpus.get('source', {})
    reasons = []
    source_age = None
    try:
        start = _as_date(corpus['effective_from'])
        end = _as_date(corpus['effective_until_exclusive']) if corpus.get('effective_until_exclusive') else None
        checked = datetime.fromisoformat(corpus['fetched_at'].replace('Z', '+00:00'))
        if checked.tzinfo is None:
            raise ValueError('source_date_requires_timezone')
        fetched = _as_date(checked)
        source_age = (today - fetched).days
        if today < start:
            reasons.append('edition_not_yet_effective')
        if end and today >= end:
            reasons.append('edition_expired')
        if (today - fetched).days > 7:
            reasons.append('snapshot_refresh_required')
        if fetched > today:
            reasons.append('snapshot_date_in_future')
    except (KeyError, ValueError, TypeError):
        reasons.append('invalid_edition_metadata')
    if not corpus.get('complete'):
        reasons.append('incomplete_corpus')
    if not all(source.get(flag) is True for flag in ('redofficial', 'redchecked', 'contentcomplete')):
        reasons.append('official_snapshot_not_reported_complete')
    return {'usable': not reasons, 'as_of': today.isoformat(), 'article_count': len(corpus.get('articles', [])),
            'citable_article_count': sum(bool(a.get('citable')) for a in corpus.get('articles', [])),
            'matched_article_count': len(corpus.get('crosscheck', {}).get('matched_articles', [])),
            'freshness_max_age_days': 7, 'source_checked_at': corpus.get('fetched_at'),
            'source_age_days': source_age,
            'source_server_date': source.get('source_server_date'),
            'complete': bool(corpus.get('complete')), 'authority': source.get('authority', 'unknown'),
            'official_currentness_verified': False, 'currentness': 'source_reported',
            'transport_authenticated': bool(source.get('transport_authenticated')),
            'effective_from': corpus.get('effective_from'), 'effective_until_exclusive': corpus.get('effective_until_exclusive'),
            'edition_date': corpus.get('edition_date'), 'fetched_at': corpus.get('fetched_at'),
            'source_url': source.get('url'), 'redid': source.get('redid'), 'reasons': reasons,
            'limitations': ['official_source_transport_is_unencrypted', 'automated_comparison_is_not_legal_attestation'],
            'crosscheck': {**{k: v for k, v in corpus.get('crosscheck', {}).items() if k != 'matched_articles'},
                           'matched_article_count': len(corpus.get('crosscheck', {}).get('matched_articles', []))}}


def parse_secondary_html(raw):
    articles, current = [], None
    for block in _parse_html(raw, 'secondary'):
        text = _clean(re.sub(r'\(в ред(?:акции|\.)[^()]{0,3000}\)', '', block['raw_text'], flags=re.I))
        match = ARTICLE.match(text) if block['tag'] == 'h3' else None
        if match:
            current = {'article': match[1], 'title': text, 'paragraphs': [], 'anchor': block['anchor']}
            articles.append(current)
        elif block['tag'] == 'h3':
            current = None
        elif current and text and 'dt-p' in block['classes']:
            if re.match(r'^(?:\d+(?:-\d+)?[).]?\s*)?(?:Абзац\w*|Част\w*|Пункт\w*)[\w\s.\-–—,]{0,150}(?:утратил\w* силу|исключен\w*)\.', text, re.I):
                continue
            if current['article'] == '424' and text.startswith('Москва, Кремль'):
                current = None
                continue
            current['paragraphs'].append(text)
    for item in articles:
        item['text'] = '\n'.join(item['paragraphs'])
        item['repealed'] = 'утратила силу' in (item['title'] + ' ' + item['text'][:100]).lower()
    return articles


def parse_inventory_html(raw):
    return {match[1]: block['text'] for block in _parse_html(raw, 'inventory')
            if (match := ARTICLE.match(block['text']))}


def _digest(value):
    if not isinstance(value, bytes):
        value = value.encode('utf-8')
    return sha256(value).hexdigest()


def _normative_tokens(value):
    # Punctuation, spacing and typography differ across publishers. Numbers and negations remain.
    return re.findall(r'[а-яёa-z]+|\d+', value.lower().replace('ё', 'е').replace('№', 'n'))


def compare_articles(official, secondary):
    secondary = {a['article']: a for a in secondary}
    mismatches, matches = [], []
    for article in official:
        other = secondary.get(article['article'])
        if not other:
            mismatches.append(article['article'])
        elif article['repealed'] and other.get('repealed'):
            matches.append(article['article'])
        elif _normative_tokens(article['text']) == _normative_tokens(other['text']):
            matches.append(article['article'])
        else:
            mismatches.append(article['article'])
    return {'matched_articles': matches, 'mismatched_articles': mismatches,
            'extra_articles': sorted(set(secondary) - {a['article'] for a in official}),
            'normalization': 'case_whitespace_punctuation_v1_numbers_negations_preserved'}


_STOPWORDS = set('и в во не на по из для до от с со к о об а или как что при если также либо его ее их он она они этот эта это все РФ ТК работник работодатель договор настоящий статья'.lower().split())
_HINTS = (
    (r'удерж|задолж|ущерб|взыск', ('137', '138', '248')),
    (r'дистанц|удален|оборудован|личн.{0,20}имуществ', ('312.6', '312.1', '312.4')),
    (r'измен|перевод|трудов.{0,20}функц', ('57', '72', '74')),
    (r'увол|расторж|прекращ', ('80', '77', '81')),
    (r'заработ|зарплат|оклад|оплат.{0,15}труд', ('129', '135', '136')),
    (r'отпуск', ('115', '122', '123')),
    (r'испытан', ('70', '71')),
    (r'сверхуроч|рабоч.{0,15}(?:врем|час)|ненормирован', ('91', '99', '101', '152')),
    (r'штраф|дисциплин|взыскан', ('192', '193')),
)


def _terms(text):
    return [word[:5] if len(word) > 5 and not word.isdigit() else word
            for word in _normative_tokens(text) if word not in _STOPWORDS and len(word) > 1]


def retrieve_articles(corpus, clause_text, limit=8):
    """BM25 candidates and disclosed topic hints, never a claim of complete legal applicability."""
    if not isinstance(clause_text, str) or len(clause_text) > 50_000 or not 1 <= limit <= 20:
        raise ValueError('invalid_article_query')
    articles = [a for a in corpus.get('articles', []) if a.get('citable') and not a.get('repealed')]
    if not articles:
        return []
    explicit = set()
    article_id = r'\d+(?:\.\d+)*(?:-\d+)?'
    reference = r'(?:\bстать[а-яё]*|\bстатей|\bст\.)[\s:]*(' + article_id + r'(?:\s*(?:[,;]|и|или)\s*' + article_id + r'){0,19})'
    for match in re.finditer(reference, clause_text, re.I):
        explicit.update(re.findall(r'\d+(?:\.\d+)*(?:-\d+)?', match[1]))
    hints = set()
    for pattern, ids in _HINTS:
        if re.search(pattern, clause_text, re.I):
            hints.update(ids)
    query = Counter(_terms(clause_text))
    counts = [Counter(_terms(a['title'] + ' ' + a['text'])) for a in articles]
    lengths = [sum(c.values()) for c in counts]
    average = sum(lengths) / max(len(lengths), 1) or 1
    frequencies = Counter(term for count in counts for term in count)
    result = []
    for article, count, length in zip(articles, counts, lengths):
        score = sum(math.log(1 + (len(articles) - frequencies[term] + .5) / (frequencies[term] + .5))
                    * count[term] * 2.2 / (count[term] + 1.2 * (.25 + .75 * length / average))
                    for term in query if count[term])
        reasons = ['lexical_bm25'] if score else []
        if article['article'] in hints:
            score += 20
            reasons.append('topic_hint')
        if article['article'] in explicit:
            score += 10_000
            reasons.append('explicit_reference')
        if score:
            result.append({**article, 'score': round(score, 4), 'retrieval_reason': reasons})
    return sorted(result, key=lambda a: (-a['score'], a['article']))[:max(limit, min(len(explicit), 20))]


def select_redaction(metadata, as_of=None):
    today = _as_date(as_of)
    if not isinstance(metadata, dict) or metadata.get('dochash') != DOCUMENT_ID:
        raise ValueError('wrong_statutory_document')
    editions = metadata.get('redactions', [])
    if not isinstance(editions, list) or not all(isinstance(e, dict) and isinstance(e.get('reddate'), str) for e in editions):
        raise ValueError('invalid_redaction_metadata')
    current = [e for e in editions if e.get('actual') is True]
    if len(current) != 1:
        raise ValueError('ambiguous_current_edition')
    selected = current[0]
    start = datetime.strptime(selected['reddate'], '%Y%m%d').date()
    later = sorted(datetime.strptime(e['reddate'], '%Y%m%d').date() for e in editions if e.get('reddate') and e['reddate'] > selected['reddate'])
    end = later[0] if later else None
    if today < start or (end and today >= end) or not all(selected.get(k) is True for k in ('redofficial', 'redchecked', 'contentcomplete')):
        raise ValueError('edition_not_current_on_date')
    if not isinstance(selected.get('redid'), int) or selected['redid'] <= 0:
        raise ValueError('invalid_redaction_id')
    return selected, end.isoformat() if end else None


def _article_digest(article):
    return _digest(article['title'] + '\n' + article['text'])


def _canonical_digest(value):
    return _digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def _evidence_digest(article):
    return _canonical_digest({k: v for k, v in article.items() if k not in {'sha256', 'evidence_sha256'}})


def _corpus_digest(corpus):
    return _canonical_digest({k: v for k, v in corpus.items() if k != 'corpus_sha256'})


def build_corpus(metadata, raw_official, raw_secondary, raw_inventory, *, raw_contents, as_of=None, fetched_at=None):
    """Build only from fixed-source captures. Any unexplained source change requires review."""
    selected, end = select_redaction(metadata, as_of)
    decoded = json.loads(raw_official)
    if not isinstance(decoded, dict) or decoded.get('error') or not isinstance(decoded.get('redtext'), str) or not decoded['redtext'].rstrip().endswith('</html>'):
        raise ValueError('incomplete_official_text')
    articles = parse_official_html(decoded['redtext'])
    secondary_text = raw_secondary.decode('utf-8') if isinstance(raw_secondary, bytes) else raw_secondary
    secondary = parse_secondary_html(secondary_text)
    inventory = parse_inventory_html(raw_inventory.decode('utf-8') if isinstance(raw_inventory, bytes) else raw_inventory)
    contents = json.loads(raw_contents)
    if not isinstance(contents, dict) or not isinstance(contents.get('data'), list) or not all(isinstance(node, dict) for node in contents['data']):
        raise ValueError('invalid_official_contents')
    nodes = {}
    for node in contents.get('data', []):
        if node.get('unit') == 'статья':
            caption = re.sub(r'<sup>([^<>]+)</sup>', r'.\1', node.get('caption', ''))
            match = ARTICLE.match(_clean(caption))
            if not match or match[1] in nodes or not re.fullmatch(r'[a-z0-9_:~\-]+', node.get('id', '')):
                raise ValueError('invalid_official_contents')
            nodes[match[1]] = node
    ids = [a['article'] for a in articles]
    if len(set(ids)) != len(ids) or len(ids) != 540 or not set(map(str, range(1, 425))) <= set(ids) or set(ids) != set(inventory) or contents.get('complete') is not True or set(ids) != set(nodes):
        raise ValueError('incomplete_article_inventory')
    crosscheck = compare_articles(articles, secondary)
    # These two documented, manually inspected publisher differences are quarantined, never cited.
    known_variants = {'318', '351.2'} if selected['reddate'] == '20260901' else set()
    if set(crosscheck['mismatched_articles']) - known_variants or crosscheck['extra_articles']:
        raise ValueError('unreviewed_statutory_text_mismatch')
    date_match = re.search(r'Редакция от\s+(\d{2}\.\d{2}\.\d{4})', secondary_text)
    # Metadata can include markup around the date, so inspect text blocks too.
    if not date_match:
        date_match = re.search(r'Редакция от\s+(\d{2}\.\d{2}\.\d{4})', re.sub('<[^>]*>', '', secondary_text))
    edition_date = datetime.strptime(date_match[1], '%d.%m.%Y').date().isoformat() if date_match else None
    effective_from = datetime.strptime(selected['reddate'], '%Y%m%d').date().isoformat()
    if not edition_date or '01.09.2026' not in secondary_text or selected['reddate'] != '20260901':
        raise ValueError('secondary_edition_requires_review')
    viewer = 'http://actual.pravo.gov.ru/content/content.html#hash=' + DOCUMENT_ID + '&ttl=0&dridx=' + str(selected['redid']) + '&bpa=ebpi'
    for article in articles:
        article['sha256'] = _article_digest(article)
        node = nodes[article['article']]
        if node.get('np') != article.get('anchor'):
            raise ValueError('article_anchor_mismatch')
        article['unit_id'] = node['id']
        article['url'] = viewer + '&gounitid=' + quote(node['id'], safe='')
        article['crosscheck_status'] = 'matched' if article['article'] in crosscheck['matched_articles'] else 'publisher_variant'
        expired = article.get('applicability_until') and _as_date(as_of) > _as_date(article['applicability_until'])
        article['citable'] = not article['repealed'] and not expired and article['crosscheck_status'] == 'matched'
        article['limitations'] = (['repealed'] if article['repealed'] else []) + (['applicability_expired'] if expired else []) + (['publisher_text_mismatch'] if article['crosscheck_status'] != 'matched' else [])
        article['evidence_sha256'] = _evidence_digest(article)
    now = fetched_at or datetime.now(timezone.utc).isoformat()
    corpus = {'schema_version': 1, 'code_id': 'TK_RF_197_FZ', 'edition_date': edition_date, 'effective_from': effective_from,
            'effective_until_exclusive': end, 'fetched_at': now, 'complete': True,
            'source': {'authority': 'official_government_bank', 'url': viewer, 'redid': selected['redid'],
                       'bank_document_identity': DOCUMENT_ID, 'source_server_date': metadata.get('serverdate'),
                       'redofficial': True, 'redchecked': True, 'contentcomplete': True, 'transport_authenticated': False,
                       'raw_sha256': _digest(raw_official), 'metadata_sha256': _digest(json.dumps(metadata, ensure_ascii=False, sort_keys=True)),
                       'metadata_hash_encoding': 'canonical_sorted_json_utf8', 'contents_raw_sha256': _digest(raw_contents),
                       'effective_date_reported': True},
            'crosscheck': {**crosscheck, 'url': SECONDARY_URL, 'raw_sha256': _digest(raw_secondary),
                          'inventory_url': INVENTORY_URL, 'inventory_raw_sha256': _digest(raw_inventory),
                          'inventory_article_count': len(inventory), 'inventory_ids_match': True},
            'statutory_sha256': _digest('\n'.join(a['sha256'] for a in articles)), 'articles': articles}
    corpus['corpus_sha256'] = _corpus_digest(corpus)
    return corpus


def load_corpus(path=None):
    path = Path(path) if path is not None else DEFAULT_PATH
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError('corpus_size_limit')
    try:
        corpus = json.loads(path.read_text(encoding='utf-8'))
        return _validate_corpus(corpus)
    except (KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        raise ValueError('invalid_statutory_corpus') from None


def _validate_corpus(corpus):
    if not isinstance(corpus, dict) or corpus.get('schema_version') != 1 or corpus.get('code_id') != 'TK_RF_197_FZ':
        raise ValueError('invalid_statutory_corpus')
    source, crosscheck, articles = corpus['source'], corpus['crosscheck'], corpus['articles']
    if not isinstance(source, dict) or not isinstance(crosscheck, dict) or not isinstance(articles, list) or len(articles) != 540 or corpus.get('complete') is not True:
        raise ValueError('invalid_statutory_corpus')
    if (corpus['edition_date'], corpus['effective_from'], corpus['effective_until_exclusive'], source['redid']) != ('2026-05-25', '2026-09-01', '2027-03-01', 492286):
        raise ValueError('unreviewed_statutory_edition')
    checked = datetime.fromisoformat(corpus['fetched_at'].replace('Z', '+00:00'))
    if checked.tzinfo is None or not _as_date(corpus['effective_from']) <= _as_date(checked) < _as_date(corpus['effective_until_exclusive']):
        raise ValueError('invalid_statutory_source_date')
    if source['authority'] != 'official_government_bank' or source['bank_document_identity'] != DOCUMENT_ID or source['transport_authenticated'] is not False or not all(source[k] is True for k in ('redofficial', 'redchecked', 'contentcomplete')):
        raise ValueError('invalid_statutory_authority_metadata')
    datetime.fromisoformat(source['source_server_date'])
    if source.get('effective_date_reported') is not True or source.get('metadata_hash_encoding') != 'canonical_sorted_json_utf8' or not all(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) for value in [source['raw_sha256'], source['metadata_sha256'], source['contents_raw_sha256'], crosscheck['raw_sha256'], crosscheck['inventory_raw_sha256']]):
        raise ValueError('invalid_statutory_provenance')
    viewer = 'http://actual.pravo.gov.ru/content/content.html#hash=' + DOCUMENT_ID + '&ttl=0&dridx=492286&bpa=ebpi'
    if source['url'] != viewer or crosscheck['url'] != SECONDARY_URL or crosscheck['inventory_url'] != INVENTORY_URL or crosscheck['inventory_ids_match'] is not True or crosscheck['inventory_article_count'] != 540:
        raise ValueError('invalid_statutory_source_identity')
    matched, mismatched = crosscheck['matched_articles'], crosscheck['mismatched_articles']
    if not isinstance(matched, list) or not isinstance(mismatched, list) or not all(isinstance(i, str) for i in matched + mismatched) or len(set(matched)) != len(matched) or len(set(mismatched)) != len(mismatched) or set(matched) & set(mismatched) or set(mismatched) - {'318', '351.2'} or crosscheck['extra_articles']:
        raise ValueError('invalid_statutory_crosscheck')
    ids = set()
    for article in articles:
        if not isinstance(article, dict) or not isinstance(article.get('article'), str) or not re.fullmatch(r'\d+(?:\.\d+)*(?:-\d+)?', article['article']) or article['article'] in ids:
            raise ValueError('invalid_statutory_article')
        ids.add(article['article'])
        if not isinstance(article.get('title'), str) or not isinstance(article.get('text'), str) or len(article['text']) > 100_000 or article.get('sha256') != _article_digest(article) or not isinstance(article['paragraphs'], list) or not all(isinstance(p, str) for p in article['paragraphs']) or '\n'.join(article['paragraphs']) != article['text']:
            raise ValueError('statutory_article_integrity')
        title_match = ARTICLE.match(article['title'])
        unit_match = re.search(r'_a(\d+(?::\d+(?:-\d+)?~)?)$', article['unit_id'])
        if not title_match or title_match[1] != article['article'] or not unit_match or unit_match[1].replace(':', '.').replace('~', '') != article['article'] or not re.fullmatch(r'p\d+', article['anchor']):
            raise ValueError('statutory_article_identity')
        expected_url = viewer + '&gounitid=' + quote(article['unit_id'], safe='')
        if article.get('url') != expected_url or re.search(r'<(?:script|iframe)|[\x00-\x08\x0b\x0c\x0e-\x1f]', article['title'] + article['text'], re.I):
            raise ValueError('invalid_statutory_evidence')
        expected_repealed = article['article'] in {'7', '85', '98', '175', '360'}
        expected_match = 'matched' if article['article'] in matched else 'publisher_variant'
        expired = article.get('applicability_until') and _as_date(checked) > _as_date(article['applicability_until'])
        expected_citable = not expected_repealed and not expired and expected_match == 'matched'
        if article['repealed'] is not expected_repealed or article['citable'] is not expected_citable or article['crosscheck_status'] != expected_match or (article['article'] == '351.2' and article.get('applicability_until') != '2018-12-31'):
            raise ValueError('invalid_statutory_citation_policy')
        if article.get('evidence_sha256') != _evidence_digest(article):
            raise ValueError('statutory_evidence_integrity')
    if ids != set(matched) | set(mismatched) or corpus.get('statutory_sha256') != _digest('\n'.join(a['sha256'] for a in articles)) or not set(map(str, range(1, 425))) <= ids or corpus.get('corpus_sha256') != _corpus_digest(corpus):
        raise ValueError('statutory_corpus_integrity')
    return corpus


def _download(client, url, params=None):
    from urllib.parse import urlsplit
    allowed = {SECONDARY_URL, INVENTORY_URL, OFFICIAL_BASE + 'redactions/', OFFICIAL_BASE + 'redtext', OFFICIAL_BASE + 'getcontent/'}
    if url not in allowed or urlsplit(url).username or urlsplit(url).password:
        raise ValueError('statutory_source_not_allowed')
    try:
        deadline = time.monotonic() + 30
        with client.stream('GET', url, params=params) as response:
            if response.status_code != 200:
                raise ValueError('statutory_fetch_failed')
            parts, size = [], 0
            for chunk in response.iter_bytes():
                if time.monotonic() > deadline:
                    raise ValueError('statutory_fetch_timeout')
                size += len(chunk)
                if size > MAX_SOURCE_BYTES:
                    raise ValueError('statutory_source_size')
                parts.append(chunk)
            return b''.join(parts)
    except ValueError:
        raise
    except Exception:
        raise ValueError('statutory_fetch_failed') from None


def refresh_corpus(path=None, *, as_of=None, transport=None):
    """Bounded public GETs only; validate everything before one atomic replacement."""
    import httpx
    path = Path(path) if path is not None else DEFAULT_PATH
    params = {'bpa': 'ebpi', 't': json.dumps({'hash': DOCUMENT_ID, 'actual': 1, 'future': 1, 'comment': 1, 'links': 0, 'currred': 1}, separators=(',', ':'))}
    with httpx.Client(timeout=httpx.Timeout(20, connect=8), trust_env=False, follow_redirects=False, transport=transport) as client:
        metadata = json.loads(_download(client, OFFICIAL_BASE + 'redactions/', params))
        selected, _ = select_redaction(metadata, as_of)
        raw = _download(client, OFFICIAL_BASE + 'redtext', {'bpa': 'ebpi', 't': str(selected['redid']), 'ttl': '0'})
        contents = _download(client, OFFICIAL_BASE + 'getcontent/', {'bpa': 'ebpi', 'rdk': str(selected['redid'])})
        secondary = _download(client, SECONDARY_URL)
        inventory = _download(client, INVENTORY_URL)
        corpus = build_corpus(metadata, raw, secondary, inventory, raw_contents=contents, as_of=as_of)
        after = json.loads(_download(client, OFFICIAL_BASE + 'redactions/', params))
        if select_redaction(after, as_of)[0]['redid'] != selected['redid']:
            raise ValueError('edition_changed_during_refresh')
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix='.tk-refresh-', suffix='.json', dir=path.parent)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as target:
            json.dump(corpus, target, ensure_ascii=False, indent=2)
            target.write('\n')
            target.flush()
            os.fsync(target.fileno())
        load_corpus(temporary)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return corpus
