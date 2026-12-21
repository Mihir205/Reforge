"""
Confidence Calculator Node.

Calculates an overall confidence score for a file transformation based on
the signals collected during the validation and testing phases.
"""

from __future__ import annotations

from automigrate.agent.state import ValidationResult

import os

# Thresholds — exported so graph.py can use them for routing decisions.
AUTO_APPROVE_THRESHOLD = float(os.getenv("CONFIDENCE_AUTO_APPROVE_THRESHOLD", "90.0"))
QUICK_REVIEW_THRESHOLD = float(os.getenv("CONFIDENCE_QUICK_REVIEW_THRESHOLD", "70.0"))


def calculate_confidence(strategy: str, validation_results: dict | ValidationResult, test_passed: bool) -> float:
    """Calculate confidence based on validation signals."""
    score = 0.0
    
    # 1. Strategy used
    if strategy == "deterministic":
        score += 40.0
        
    if isinstance(validation_results, ValidationResult):
        validation_results = {validation_results.stage: validation_results}
    for stage, points in {"AST": 10, "TypeCheck": 15, "Lint": 10, "VerificationAgent": 5}.items():
        result = validation_results.get(stage)
        if result and result.passed and not result.skipped:
            score += points
    return score + (20 if test_passed else 0)
