"""Exact verdicts. One word per stage, never rounded up.

  PROVED      the kernel checked it; no sorry/admit; axioms only propext, Classical.choice, Quot.sound
  SORRY       it builds, but some theorem still has a hole (named in the report)
  FAILED      the build, the test, or the check failed
  NOT_PROVEN  bytecode refinement was attempted and not established (sos prove's own word)
  PASSED      a test/build stage succeeded (tests are evidence, not proof)
  SKIPPED     not run, with the reason
"""
PROVED, SORRY, FAILED, NOT_PROVEN, PASSED, SKIPPED = "PROVED", "SORRY", "FAILED", "NOT_PROVEN", "PASSED", "SKIPPED"


def lean_verdict(v: dict) -> str:
    if not v.get("build_ok"):
        return FAILED
    if v.get("verified"):
        return PROVED
    if v.get("source_holes") or v.get("sorry_warnings") or v.get("with_sorry"):
        return SORRY
    return FAILED


def overall(stages: dict) -> str:
    vals = [s.get("verdict") for s in stages.values() if s.get("verdict") != SKIPPED]
    if FAILED in vals:
        return FAILED
    if SORRY in vals:
        return SORRY
    return "VERIFIED (source spec proved; see stages for what is tested vs proved)" if PROVED in vals else PASSED
