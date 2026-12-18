"""Deterministic citation verifier: plain regex + set membership. No LLM involved.

Why it exists: the LLM is persuasive, not trustworthy. It can invent a citation, or
cite something it was never shown. This check makes a fabricated or unauthorised
citation mechanically impossible to slip through, because the ONLY allowed
citations are chunk IDs that retrieval just returned to THIS user (already
ACL-filtered). Anything else is, by definition, hallucinated or unauthorised.
"""
import re

# A citation looks like [a1b2c3d4e5f6-c003], optionally several: [id1, id2],
# or with a label the model likes to add: [source: id1]. Step 1 finds bracket groups;
# step 2 finds ID-shaped tokens inside them (our IDs are "<doc_id>-c<index>").
_BRACKET_RE = re.compile(r"\[([^\[\]\n]{1,300})\]")
_ID_RE = re.compile(r"[A-Za-z0-9]{6,}-c\d{1,4}")


def verify_citations(
    text: str, allowed_chunk_ids: set[str], require_citation: bool = True
) -> dict:
    """Verify every citation in `text` against `allowed_chunk_ids`.

    Returns:
        verified          True only if there are no invalid IDs AND (when
                          require_citation) at least one valid citation.
        valid_citations   unique valid IDs, in order of first appearance
        invalid_citations unique IDs that were NOT in the permitted set
        cleaned_text      `text` with invalid IDs removed (empty brackets dropped)
        reason            "ok" | "invalid_citation" | "no_citations"
    """
    valid: list[str] = []
    invalid: list[str] = []

    def classify_group(match: re.Match) -> str:
        """Called once per [...] group. Rebuilds it keeping only valid IDs."""
        content = match.group(1)
        ids = _ID_RE.findall(content)
        if not ids:  # not a citation at all, e.g. "[draft]" or "[1]": leave untouched
            return match.group(0)
        kept = []
        for cid in ids:
            if cid in allowed_chunk_ids:
                if cid not in valid:
                    valid.append(cid)
                kept.append(cid)
            elif cid not in invalid:
                invalid.append(cid)
        # Group becomes "[id1, id2]" of valid IDs only, or disappears if none survive.
        return f"[{', '.join(kept)}]" if kept else ""

    cleaned = _BRACKET_RE.sub(classify_group, text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)             # tidy gaps left by removals
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned).strip()

    if invalid:
        verified, reason = False, "invalid_citation"
    elif require_citation and not valid:
        verified, reason = False, "no_citations"
    else:
        verified, reason = True, "ok"

    return {
        "verified": verified,
        "valid_citations": valid,
        "invalid_citations": invalid,
        "cleaned_text": cleaned,
        "reason": reason,
    }
