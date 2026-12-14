"""Splits text into words in any script.

Python's \\w leaves out the vowel signs that Indian scripts are written with, so "खाना" used to come out as "ख" and "न", and different
words looked the same. Everything that compares names goes through here.
"""

import re
import unicodedata

# Vowel signs and other marks that belong to the letter before them, from every script used in the Language menu and more.
MARKS = "".join(char for code in (*range(0x300, 0x2000), *range(0xA800, 0xAC00)) if unicodedata.category(char := chr(code))[0] == "M")
WORD = re.compile(rf"(?:[^\W\d_]|[{MARKS}])+")
HIDDEN = re.compile("[​-‏⁠﻿]")  # joiners that change how a word looks, not what it is
DOTS = re.compile("[़়]")  # the dot in गिरफ़्तार, which many people leave out


def tidy(text):
    """The same word typed two ways becomes the same text."""
    return DOTS.sub("", unicodedata.normalize("NFD", HIDDEN.sub("", text))) if not text.isascii() else text


def words_in(text):
    """The words, lower case, without digits or punctuation."""
    return WORD.findall(unicodedata.normalize("NFC", tidy(text)).casefold())
