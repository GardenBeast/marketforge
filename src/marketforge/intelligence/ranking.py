from marketforge.domain import BusinessProfile, Candidate


def _tokens(value: str) -> set[str]:
    import re

    words = re.findall(r"[a-zа-яё0-9]+", value.lower())
    return {word[:5] if len(word) >= 5 else word for word in words if len(word) > 2}


def rank_candidates(profile: BusinessProfile, candidates: list[Candidate], ranker=None) -> list[Candidate]:
    if ranker is not None:
        return ranker.rank_competitors(profile, candidates)
    desired = _tokens(f"{profile.niche} {profile.product}")
    ranked: list[Candidate] = []
    for candidate in candidates:
        haystack = _tokens(f"{candidate.name} {candidate.snippet}")
        overlap = len(desired & haystack)
        score = min(1.0, overlap / max(1, len(desired)))
        reasons = [f"Совпало терминов профиля: {overlap}"]
        if not overlap:
            reasons.append("Семантическая релевантность не подтверждена текстом результата")
        ranked.append(candidate.model_copy(update={"relevance": score, "reasons": reasons}))
    return sorted(ranked, key=lambda item: (item.relevance or 0, item.name), reverse=True)
