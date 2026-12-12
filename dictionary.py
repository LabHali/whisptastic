# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Personal dictionary: words Whisptastic should spell your way.

~/.config/whisptastic/dictionary.txt, one entry per line, UTF-8:
    Codex                 a word: Whisper gets it as a spelling hint
    Codecs -> Codex       a replacement: what was heard becomes the word on the right, also for Parakeet
    slash -> /            the right side of a replacement may be symbols only; a slash joins: src/main
    # comment             blank lines and lines starting with # are ignored

Replacements work on whole words, ignore upper and lower case and run in one pass, so a result is never
replaced again. The file is the only store: the settings window edits its lines and keeps comments.
"""
import os
from pathlib import Path
import re
import stat
import unicodedata

PATH = Path.home() / '.config/whisptastic/dictionary.txt'
ARROW = '->'
MAX_BYTES = 64 * 1024
MAX_ENTRIES = 500
MAX_SIDE = 100  # characters per word or heard phrase
# whisper.cpp keeps at most n_text_ctx/2 = 224 tokens of a prompt and silently drops the front of a longer one.
# German technical words are often 3 to 4 characters per token, so 500 characters stay below that.
MAX_PROMPT = 500
JOINERS = frozenset('/\\')  # a replacement of only these glues to its neighbours (src/main)
PATH_CHARS = frozenset('/\\._-~')
# Spoken symbols built in, as in macOS and Dragon dictation, in English and German (technical German often uses the
# English word). Only the names of the sign: a bare "percent"/"Prozent" stays a word, so "zehn Prozent" keeps reading.
# Per sign: the names to say (listed in the settings) and variants the models also write (spelling, German cases).
SYMBOL_NAMES = (('/', ('slash', 'forward slash', 'Schrägstrich'), ()),
                ('\\', ('backslash', 'umgekehrter Schrägstrich'),
                 ('back slash', 'back-slash', 'umgekehrten Schrägstrich', 'umgekehrtem Schrägstrich')),
                ('%', ('percent sign', 'Prozentzeichen'), ()))
SPOKEN_SYMBOLS = tuple((heard, sign) for sign, names, variants in SYMBOL_NAMES for heard in names + variants)
HEADER = ('# Whisptastic dictionary. One entry per line:\n'
          '#   Word             spelling hint for Whisper\n'
          '#   heard -> Word    replacement after recognition (Whisper and Parakeet)\n')


def clean_side(text, symbols=False):
    """One side of an entry, normalised, or None if it is empty, too long or has invisible characters.
    Without letters or digits only if symbols is set: the written side of a replacement (slash -> /)."""
    text = ' '.join(unicodedata.normalize('NFC', text).split())
    if not text or len(text) > MAX_SIDE or ARROW in text:
        return None
    if any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Co', 'Cn', 'Zl', 'Zp') for c in text):
        return None
    if not symbols and not any(c.isalnum() for c in text):
        return None
    return text


def parse_line(line):
    """(heard, word), (None, word), 'skip' for comments and blank lines, or None for an invalid line."""
    stripped = line.strip()
    if not stripped or stripped.startswith('#'):
        return 'skip'
    heard, arrow, word = stripped.partition(ARROW)
    if not arrow:
        word = clean_side(stripped)
        return (None, word) if word else None
    heard, word = clean_side(heard), clean_side(word, symbols=True)
    if not heard or not word or heard == word:  # capitals alone may change: opencode -> OpenCode
        return None
    return heard, word


class Dictionary:
    def __init__(self, text='', symbols=False):
        """text: the dictionary file. symbols: also replace SPOKEN_SYMBOLS; an own entry for the same phrase wins.
        They are rules only, never entries: not listed, not written to the file and no hint for Whisper."""
        self.lines = text.split('\n') if text else []
        self.entries = []  # (line index, heard or None, word)
        self.invalid = []  # 1-based line numbers
        for index, line in enumerate(self.lines):
            entry = parse_line(line)
            if entry == 'skip':
                continue
            if entry is None or len(self.entries) >= MAX_ENTRIES:
                self.invalid.append(index + 1)
                continue
            self.entries.append((index, *entry))
        self.rules = {}
        phrases = []
        for _index, heard, word in self.entries:
            if heard is not None and heard.casefold() not in self.rules:
                self.rules[heard.casefold()] = word  # the first entry for a phrase wins
                phrases.append(heard)
        self.builtin = set()  # spoken symbols in use (no own entry): never part of a hyphenated word
        for heard, word in SPOKEN_SYMBOLS if symbols else ():
            if heard.casefold() not in self.rules:
                self.rules[heard.casefold()] = word
                self.builtin.add(heard.casefold())
                phrases.append(heard)
        self.pattern = None
        if self.rules:
            # longest phrase first, so "Open AI" beats "Open"; spaces inside a phrase match any spacing
            alternatives = sorted(phrases, key=len, reverse=True)
            body = '|'.join(r'\s+'.join(re.escape(part) for part in phrase.split()) for phrase in alternatives)
            # Lookarounds instead of \b: phrases may start or end with characters that are not letters (C++, .NET)
            self.pattern = re.compile(rf'(?<!\w)(?:{body})(?!\w)', re.IGNORECASE)

    def words(self):
        """Unique words for the Whisper hint, in file order: plain words and the right side of replacements.
        Pure symbols (slash -> /) are left out, they are no spelling."""
        seen, out = set(), []
        for _index, _heard, word in self.entries:
            if word.casefold() not in seen and any(c.isalnum() for c in word):
                seen.add(word.casefold())
                out.append(word)
        return out

    def prompt(self):
        """Spelling hint for whisper-cli --prompt, or None. Cut at a whole word below MAX_PROMPT."""
        text = ''
        for word in self.words():
            candidate = f'{text}, {word}' if text else word
            if len(candidate) + 1 > MAX_PROMPT:
                break
            text = candidate
        return text + '.' if text else None

    def apply(self, text):
        """Replacements in one pass. A replacement that is only slashes (slash -> /) joins its neighbours, as in
        dictation apps: "src slash main" becomes src/main. A side next to punctuation (a comma) keeps its space."""
        if self.pattern is None:
            return text
        text = unicodedata.normalize('NFC', text)
        plain, words, end = [], [], 0
        for match in self.pattern.finditer(text):
            key = ' '.join(match.group().split()).casefold()
            if key in self.builtin and '-' in (text[match.start() - 1:match.start()], text[match.end():match.end() + 1]):
                continue  # "Schrägstrich-Zeichen" talks about the sign, it is no sign
            plain.append(text[end:match.start()])
            words.append(self.rules.get(key, match.group()))
            end = match.end()
        plain.append(text[end:])
        for i, word in enumerate(words):
            if not all(c in JOINERS for c in word):
                continue
            before = plain[i].rstrip() or (words[i - 1] if i else '')
            after = plain[i + 1].lstrip() or (words[i + 1] if i + 1 < len(words) else '')
            if before and after and _joins_left(before):  # at the very end it stays apart: "Ich drücke /"
                plain[i] = plain[i].rstrip()
            if after and _joins_right(after):
                plain[i + 1] = plain[i + 1].lstrip()
        return ''.join(part for pair in zip(plain, words + ['']) for part in pair)


def _joins(char):
    """True if a joining slash may glue to this neighbour: a letter, digit or a character of a path."""
    return char.isalnum() or char in PATH_CHARS


def _joins_left(text):
    """The text before a joining slash ends in something it glues to. A dot after a word ends the sentence
    ("Fertig. slash home" keeps its space), a dot of a path does not (".. slash src" is ../src). A drive letter
    glues too ("C: backslash Users" is C:\\Users), a colon after a word does not ("Pfad: slash home")."""
    token = text.split()[-1]
    if token.endswith('.'):
        return not token.rstrip('.')[-1:].isalnum()
    if token.endswith(':'):
        return len(token) == 2 and token[0].isascii() and token[0].isalpha()
    return _joins(token[-1])


def _joins_right(text):
    """The text after a joining slash starts with something it glues to; a dot only as the start of a name
    (".config"), not a lone full stop."""
    if text[0] == '.':
        return len(text) > 1 and not text[1].isspace()
    return _joins(text[0])


def read(path=None):
    """The file's text: '' if it does not exist. Only a regular file of at most MAX_BYTES is read."""
    path = PATH if path is None else path
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return ''
    except OSError as exc:
        raise DictionaryError('dict.unreadable') from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise DictionaryError('dict.unreadable')
        data = os.read(fd, MAX_BYTES + 1)
    except OSError as exc:  # a disk or network error after opening: the same message as before opening
        raise DictionaryError('dict.unreadable') from exc
    finally:
        os.close(fd)
    if len(data) > MAX_BYTES:
        raise DictionaryError('dict.too_big')
    try:
        return data.decode('utf-8')
    except UnicodeError:
        raise DictionaryError('dict.not_utf8') from None


def load(path=None, symbols=False):
    """The dictionary, or an empty one if the file is missing or cannot be used (dictation must still work).
    symbols: with the built-in SPOKEN_SYMBOLS, also when the file cannot be used."""
    path = PATH if path is None else path
    try:
        return Dictionary(read(path), symbols)
    except (DictionaryError, OSError):
        return Dictionary(symbols=symbols)


def write(text, path=None):
    path = PATH if path is None else path
    data = text.encode('utf-8')
    if len(data) > MAX_BYTES:
        raise DictionaryError('dict.too_big')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add(heard, word, path=None):
    """Appends an entry to the current file content. Returns the new Dictionary."""
    path = PATH if path is None else path
    raw_heard = heard.strip() if heard else ''
    heard = clean_side(raw_heard) if raw_heard else None
    word = clean_side(word or '', symbols=bool(heard))
    line = f'{heard} {ARROW} {word}' if heard else word
    if not word or (raw_heard and not heard) or line.startswith('#') or parse_line(line) in (None, 'skip'):
        raise DictionaryError('dict.invalid_entry')
    current = read(path)
    if len(Dictionary(current).entries) >= MAX_ENTRIES:
        raise DictionaryError('dict.full')
    text = current or HEADER
    text = text + ('' if text.endswith('\n') else '\n') + line + '\n'
    write(text, path)
    return Dictionary(text)


def remove(index, line, path=None):
    """Removes line number index (0-based) if the file still has exactly that line there. Returns the new
    Dictionary, or None if the file changed in the meantime (the caller reloads and shows the new state)."""
    path = PATH if path is None else path
    current = Dictionary(read(path))
    if index >= len(current.lines) or current.lines[index] != line:
        return None
    text = '\n'.join(current.lines[:index] + current.lines[index + 1:])
    write(text, path)
    return Dictionary(text)


def ensure(path=None):
    """Creates the file with its explanation if it is missing, so it can be opened in an editor."""
    path = PATH if path is None else path
    if read(path) == '':
        if not path.exists():
            write(HEADER, path)


class DictionaryError(Exception):
    """Carries an i18n key."""
