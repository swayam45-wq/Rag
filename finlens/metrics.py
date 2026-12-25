"""Page-level scoring shared by retrieval experiments."""
from statistics import mean


def distinct_pages(hits):
    """Take the first (best) chunk for each (filing, physical PDF page)."""
    seen = set()
    for hit in hits:
        key = hit.payload["document_id"], hit.payload["page"]
        if key not in seen:
            seen.add(key)
            yield hit


def quoted_groups(passages, evidence):
    """Check each group against one returned passage on an accepted page.

    Strict text diagnostic only. A paraphrase or a quote split across two
    chunks can fail even if the user could answer from the retrieved page.
    """
    matched = []
    for group in evidence:
        doc = group["document_id"]
        for source in [group, *group.get("alternatives", [])]:
            text = passages.get((doc, source["page"]), "")
            text = " ".join(text.split())
            if all(quote in text for quote in source["quotes"]):
                matched.append(doc)
                break
    return matched


def score(ranking, evidence):
    if not evidence:
        raise ValueError("Abstention requires separate scoring")
    positions = {pair: rank for rank, pair in enumerate(ranking, 1)}
    group_ranks = {}
    for group in evidence:
        doc = group["document_id"]
        candidates = [group, *group.get("alternatives", [])]
        ranks = [positions.get((doc, entry["page"])) for entry in candidates]
        group_ranks[doc] = min((r for r in ranks if r is not None), default=None)
    first = min((r for r in group_ranks.values() if r is not None), default=None)
    return dict(group_ranks=group_ranks, first_rank=first, hit_at_1=first == 1,
                hit_at_5=first is not None and first <= 5,
                all_at_5=all(r is not None and r <= 5 for r in group_ranks.values()),
                reciprocal_rank=1 / first if first else 0.0)


def summarize(rows):
    result = {"questions": len(rows)}
    for key in ("hit_at_1", "hit_at_5", "all_at_5"):
        count = sum(row[key] for row in rows)
        result[key] = {"count": count, "rate": round(count / len(rows), 6)}
    result["mrr"] = round(mean(row["reciprocal_rank"] for row in rows), 6)
    return result
