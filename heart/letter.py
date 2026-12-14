"""The sealed letter. Its key is built from two things: a random key in this repo's secrets, and the answers to all
100 puzzles, in order. So the letter only opens for a repo that lived through every puzzle: every save is a piece
of the key.

When the repo dies, the robot deletes both secrets (the random key and the puzzle seed). After that, the key can't
be rebuilt by anyone, including the owner.
"""
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from heart import puzzles


def all_answers(seed):
    return [puzzles.make(seed, day)[1] for day in range(1, puzzles.LAST_DAY + 1)]


def key(secret_key, seed):
    joined = ",".join(str(a) for a in all_answers(seed)).encode()
    return hashlib.sha256(b"this-repo-dies letter|" + secret_key + b"|" + joined).digest()


def seal(text, secret_key, seed):
    nonce = os.urandom(12)
    return nonce + AESGCM(key(secret_key, seed)).encrypt(nonce, text.encode("utf-8"), None)


def unseal(raw, secret_key, seed):
    """The letter's text. Raises if the key or the seed is wrong."""
    return AESGCM(key(secret_key, seed)).decrypt(raw[:12], raw[12:], None).decode("utf-8")
