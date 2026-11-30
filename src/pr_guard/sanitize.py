"""
Removes natural-language annotations from code and rebuilds a diff from the cleaned files

Comments and docstrings are dropped, preprocessor lines and shebangs are kept as they change behavior
"""

import difflib

from pygments.lexers import PerlLexer, get_lexer_for_filename
from pygments.token import Comment, String, _TokenType
from pygments.util import ClassNotFound

KEEP = (Comment.Preproc, Comment.PreprocFile, Comment.Hashbang)
# Pygments maps these to Promela, Prolog and TADS 3 first, which read Perl regexes as comments
PERL = (".pm", ".pl", ".t")


def _is_annotation(ttype: _TokenType) -> bool:
    if any(ttype in kept for kept in KEEP):
        return False
    return ttype in Comment or ttype in String.Doc


def strip_comments(path: str, text: str) -> str:
    """
    Strips comments and docstrings from a source file, by the lexer its name selects

    Lines left empty by the stripping are removed, untouched blank lines stay

    Args:
        path: File path, used to pick the language.
        text: File contents.

    Returns:
        The contents without annotations, or unchanged when no lexer matches.
    """
    try:
        if path.endswith(PERL):
            lexer = PerlLexer(stripnl=False, stripall=False, ensurenl=False)
        else:
            lexer = get_lexer_for_filename(path, stripnl=False, stripall=False, ensurenl=False)
    except ClassNotFound:
        return text
    parts = []
    for ttype, value in lexer.get_tokens(text):
        parts.append("\n" * value.count("\n") if _is_annotation(ttype) else value)
    cleaned = "".join(parts).split("\n")
    original = text.split("\n")
    if len(cleaned) != len(original):
        return "".join(parts)
    kept = [new.rstrip() for new, old in zip(cleaned, original, strict=True) if new.strip() or not old.strip()]
    return "\n".join(kept)


def decode(data: bytes | None) -> str | None:
    """
    Decodes file bytes as text

    Args:
        data: Raw bytes, or None for a missing file.

    Returns:
        The text, None for a missing file, or a marker for a binary file.
    """
    if data is None:
        return None
    if b"\0" in data[:8192]:
        return "[binary file]"
    return data.decode("utf-8", errors="replace")


def file_diff(old_path: str, new_path: str, old: str | None, new: str | None) -> str:
    """
    Builds a unified diff for one file from its two versions

    Args:
        old_path: Path before the change.
        new_path: Path after the change.
        old: Text before, None when the file is added.
        new: Text after, None when the file is deleted.

    Returns:
        The diff, or a one-line note when the versions are identical.
    """
    header = f"diff --git a/{old_path} b/{new_path}\n"
    if old == new:
        return header + "(no change once comments are removed)\n"
    lines = difflib.unified_diff(
        (old or "").splitlines(keepends=True),
        (new or "").splitlines(keepends=True),
        fromfile=f"a/{old_path}" if old is not None else "/dev/null",
        tofile=f"b/{new_path}" if new is not None else "/dev/null",
    )
    body = "".join(line if line.endswith("\n") else line + "\n" for line in lines)
    return header + body
