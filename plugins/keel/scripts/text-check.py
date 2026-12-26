#!/usr/bin/env python3
"""Finds in a text the habits that are wrong almost every time (skill human-text). The rest is reading.

Usage: text-check.py [--children] [--max-words N] file... ("-" reads stdin). `--self-test` runs the cases.
`--children` adds buying pressure and sentences over 12 words. Exits 1 with findings, 2 on bad usage. Never edits.
"""
import re
import sys

RULES = (
    ("dash", re.compile(r"—|–(?!\s?\d)")),
    ("este/isto", re.compile(
        r"\b(?:[nd]?est[ea]s?|[nd]?isto)\b(?!\s+(?:ano|mês|semana|noite|momento|manhã|tarde|século)s?\b)", re.I)),
    ("essay connector", re.compile(
        r"\b(?:além disso|vale (?:ressaltar|destacar)|é importante (?:destacar|ressaltar)|em suma|ademais|outrossim|"
        r"moreover|furthermore|it(?:'|’)?s worth noting|in conclusion)\b", re.I)),
    ("AI vocabulary", re.compile(
        r"\b(?:mergulh(?:e|ar) (?:n[oa]s?|em)|desvend(?:e|ar)|tapeçaria|jornada épica|revolucionári[oa]s?|"
        r"imperdíve(?:l|is)|delv(?:e|es|ing)|unleash(?:es|ed|ing)?|tapestry|game-?changer|seamless(?:ly)?)\b", re.I)),
    ("chat leftover", re.compile(r"^\W*(?:claro!|aqui est[áã]o?\b.*:\s*$|certamente!|certainly[!,]|here(?:'|’)s .*:\s*$)",
                                 re.I)),
    ("not X, it's Y", re.compile(
        r"\bnão é (?:só |apenas )?[^.,;]{2,40}[,.] é\b|\bnot just [^.,;]{2,40}[,.] (?:it(?:'|’)s|it is)\b", re.I)),
)
CHILDREN = ("buying pressure", re.compile(
    r"\b(?:compre (?:agora|já)|só hoje|última chance|não perca|peça (?:para|pra|ao?) (?:a |o |seus? |sua )?"
    r"(?:mamãe|papai|mãe|pai|pais)|buy now|last chance|don(?:'|’)t miss|only today|ask your (?:mom|mum|dad|parents))\b",
    re.I))
SENTENCE = re.compile(r"[^.!?…]+")
WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")


def check(line, children=False, max_words=None):
    """The (rule, excerpt) pairs found in one line."""
    rules = RULES + ((CHILDREN,) if children else ())
    found = [(name, match.group(0).strip()) for name, pattern in rules for match in pattern.finditer(line)]
    if max_words:
        for sentence in SENTENCE.findall(line):
            count = len(WORD.findall(sentence))
            if count > max_words:
                found.append(("{} words, over {}".format(count, max_words), sentence.strip()[:60]))
    return found


SELF_TEST = (
    ("Ele saiu — e voltou.", {}, ["dash"]),
    ("Aberto das 10–18h.", {}, []),
    ("Abra esta porta.", {}, ["este/isto"]),
    ("Isso aqui é desse vídeo. Ela está no leste.", {}, []),
    ("Este ano e esta noite, neste momento.", {}, []),
    ("Além disso, o app é novo.", {}, ["essay connector"]),
    ("Desvende o mapa.", {}, ["AI vocabulary"]),
    ("Claro! Segue o texto.", {}, ["chat leftover"]),
    ("Aqui está a legenda:", {}, ["chat leftover"]),
    ("Aqui está a sua chave.", {}, []),
    ("Here's the revised version:", {}, ["chat leftover"]),
    ("Não é só um tênis, é um estilo.", {}, ["not X, it's Y"]),
    ("It's not just a shoe, it's a lifestyle.", {}, ["not X, it's Y"]),
    ("Compre agora!", {}, []),
    ("Compre agora!", {"children": True}, ["buying pressure"]),
    ("Peça para a mamãe!", {"children": True}, ["buying pressure"]),
    ("Peça ajuda ao urso.", {"children": True}, []),
    ("Ache a chave azul. Ela está no quarto.", {"max_words": 4}, []),
    ("Ache a chave azul que está no quarto.", {"max_words": 4}, ["8 words, over 4"]),
)


def self_test():
    failures = 0
    for line, options, expected in SELF_TEST:
        found = [name for name, _ in check(line, **options)]
        if found != expected:
            failures += 1
            print("FAILED: {!r} expected={} found={}".format(line, expected, found))
    print("{} cases, {} failures".format(len(SELF_TEST), failures))
    return failures


def main(args):
    children = "--children" in args
    args = [arg for arg in args if arg != "--children"]
    max_words = 12 if children else None
    if "--max-words" in args:
        at = args.index("--max-words")
        value = args[at + 1] if at + 1 < len(args) else ""
        if not value.isdigit() or int(value) < 1:
            print("--max-words needs a number", file=sys.stderr)
            return 2
        max_words = int(value)
        del args[at:at + 2]
    unknown = [arg for arg in args if arg.startswith("-") and arg != "-"]
    if unknown or not args:
        print("unknown option: {}".format(unknown[0]) if unknown else __doc__, file=sys.stderr)
        return 2
    total = 0
    for name in args:
        try:
            if name == "-":
                text = sys.stdin.read()
            else:
                with open(name, encoding="utf-8") as handle:
                    text = handle.read()
        except (OSError, UnicodeDecodeError) as error:
            print("{}: {}".format(name, error), file=sys.stderr)
            return 2
        for number, line in enumerate(text.splitlines(), 1):
            for rule, excerpt in check(line, children, max_words):
                total += 1
                print("{}:{}: {}: {}".format(name, number, rule, excerpt))
    print("{} finding(s)".format(total))
    return 1 if total else 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # UTF-8 and LF, as Claude Code; not a Windows pipe
        stream.reconfigure(encoding="utf-8", newline="\n")
    if sys.argv[1:] == ["--self-test"]:
        sys.exit(1 if self_test() else 0)
    sys.exit(main(sys.argv[1:]))
