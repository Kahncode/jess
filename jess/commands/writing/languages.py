"""Which language a text of yours is likely in, by its small words: enough to spread a sample, never to write in one."""

import re
import unicodedata

_SMALL_WORDS = {
    "en": "the and you is are for with this that have not will can of to we be it on your",
    "fr": "le la les des est et vous je pour dans une que pas sur nous avec ce au bonjour merci",
    "nl": "de het een en ik je van is niet dat voor met op zijn we aan ook heb bedankt groeten",
    "de": "der die das und ist ich nicht mit ein eine sie wir für auf den von zu dem danke grüße",
    "es": "el los las que por para una con es no se del hola gracias un en lo como más usted",
    "it": "il che di per una con non sono è del gli ciao grazie questo anche ti della ho un",
    "pt": "o os que não para uma com é do da em um por obrigado olá você está muito mais",
}
_KNOWN = {language: frozenset(words.split()) for language, words in _SMALL_WORDS.items()}
_WORD = re.compile(r"[^\W\d_]+")
_LATIN = "LATIN"


def language_of(text: str) -> str:
    """Its code; the name of its script when it isn't a Latin one; empty when nothing tells."""
    letters = [each for each in text if each.isalpha()]
    scripts = [unicodedata.name(each, "").partition(" ")[0] for each in letters[:200]]
    if scripts and scripts.count(_LATIN) < len(scripts) / 2:
        return max(set(scripts), key=scripts.count).lower()
    said = [each.casefold() for each in _WORD.findall(text)]
    counted = {language: sum(each in small for each in said) for language, small in _KNOWN.items()}
    best = max(counted, key=lambda each: counted[each])
    return best if counted[best] else ""
