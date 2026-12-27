"""İki sonucu karşılaştırır ve kalite sınırlarını uygular."""


def compare(old: dict, new: dict) -> dict:
    """Yalnız iki sonuçta da aynı olan soruları karşılaştırır.

    Soru eklemek, silmek veya beklentiyi değiştirmek modelin iyileştiği ya da bozulduğu anlamına
    gelmez; bu sorular oran hesabına girmez.
    """
    before = {case["id"]: case for case in old["cases"]}
    shared = [
        (before[case["id"]], case)
        for case in new["cases"]
        if case["id"] in before and before[case["id"]]["case_hash"] == case["case_hash"]
    ]
    count = len(shared)
    old_accuracy = sum(a["passed"] for a, _ in shared) / count if count else None
    new_accuracy = sum(b["passed"] for _, b in shared) / count if count else None
    return {
        "old_model": old["model"],
        "old_created_at": old["created_at"],
        "shared": count,
        "old_accuracy": old_accuracy,
        "new_accuracy": new_accuracy,
        "change": new_accuracy - old_accuracy if count else None,
        "broken": [b["id"] for a, b in shared if a["passed"] and not b["passed"]],
        "fixed": [b["id"] for a, b in shared if not a["passed"] and b["passed"]],
        "not_compared": len(new["cases"]) - count,
    }


def gate_failures(
    result: dict, diff: dict | None, min_accuracy: float | None, max_drop: float | None
) -> list[str]:
    failures = []
    accuracy = result["summary"]["accuracy"]
    if min_accuracy is not None and accuracy < min_accuracy - 1e-9:
        failures.append(f"Doğruluk %{accuracy * 100:.1f}, alt sınır %{min_accuracy * 100:.1f}")
    if max_drop is not None and diff and -diff["change"] > max_drop + 1e-9:
        failures.append(
            f"Doğruluk {-diff['change'] * 100:.1f} puan düştü, izin verilen {max_drop * 100:.1f}"
        )
    return failures
