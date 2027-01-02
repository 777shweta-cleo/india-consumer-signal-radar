"""Small text helpers shared by collectors and the summary builder."""
import re

STOPWORDS = set("""
a about above after again against all also am an and any are aren't as at be because been before being below
between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few
for from further had hadn't has hasn't have haven't having he her here hers herself him himself his how i i'm
if in into is isn't it it's its itself just let's like me more most much my myself no nor not now of off on once
only or other our ours ourselves out over own really same she should shouldn't so some such than that that's the
their theirs them themselves then there these they this those through to too under until up us very was wasn't
we were weren't what when where which while who whom why will with won't would wouldn't you your yours yourself
yourselves get got getting go going know think want need anyone someone something anything thing things one two
use using used make made good best new help please thanks thank any guys hi hey ok okay im ive dont cant doesnt
didnt isnt wasnt also still even well way lot lots much many every day days time week weeks month months year
years today yesterday tomorrow post posts question questions reddit sub subreddit people person india indian
recommend recommendations suggestion suggestions suggest review reviews buy bought try tried trying work works
worked looking look looks feel feels felt since ago back first last next per vs etc u ur amp x removed deleted
""".split())

_TOKEN = re.compile(r"[a-z][a-z0-9'\-]+")


def normalise(text):
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def contains_term(text, term):
    """Whole-word / whole-phrase match, case-insensitive."""
    pattern = r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])"
    return re.search(pattern, normalise(text)) is not None


def tokens(text):
    return [t.strip("'-") for t in _TOKEN.findall(normalise(text)) if t.strip("'-")]


def ngrams(text, sizes=(1, 2)):
    """Unigrams and bigrams with stopwords removed; each n-gram counted once per document."""
    toks = tokens(text)
    found = set()
    for n in sizes:
        for i in range(len(toks) - n + 1):
            gram = toks[i:i + n]
            if any(g in STOPWORDS or len(g) < 3 or g.isdigit() for g in gram):
                continue
            found.add(" ".join(gram))
    return found
