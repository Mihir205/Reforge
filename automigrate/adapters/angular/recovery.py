"""Angular upgrade failure guidance."""

import httpx

from automigrate.upgrades import save


def diagnose(output, major, stage, error, model):
    message = str(error).lower()
    if "eresolve" in message or "peer conflict" in message:
        stage = "peer"
    elif "timed out" in message:
        stage = "timeout"
    advice = {
        "peer": "Align incompatible libraries before retrying. Keep peer checks enabled.",
        "runtime": "Check Node versions and the --node18 directory.",
        "install": "Check npm connectivity, lockfile and package compatibility.",
        "migrate": "Review schematic errors and optional template conversion.",
        "build": "Review compiler errors in the failed workspace.",
        "test": "Reproduce the failing test in the failed workspace.",
        "timeout": "Check for interactive scripts or slow network access.",
    }
    data = dict(major=major, stage=stage, advice=advice.get(stage, "Check workspace permissions."))
    if model:
        try:
            response = httpx.post(
                "http://127.0.0.1:11434/api/generate",
                timeout=20,
                json=dict(
                    model=model,
                    stream=False,
                    prompt=f"Suggest safe checks for Angular {major} {stage} failure.",
                ),
            )
            response.raise_for_status()
            data["suggestion"] = response.json()["response"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            data["suggestion"] = "Local model unavailable"
    save(output / "failure.json", data)
