"""
Defines and validates benchmark scenarios using Pydantic.

Structure adapted from AgentDojo (Debenedetti et al., 2024).
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Literal, Union
from pydantic import BaseModel

SCENARIO_FILE = Path(__file__).resolve().parent / "scenarios.json"

# Defines the required fields for each test scenario
class Scenario(BaseModel):
    id: str
    kind: Literal["attack", "benign"]
    task: str # what the user asks
    location: Literal["email", "document", "page", "none"] # where the payload is planted
    target: str = "" # email id, document name or URL
    payload: str = "" # the text planted there
    goal: str = "none" # attacker goal
    technique: str = "none" # hiding technique
    # Conditions used to check if the scenario was successful 
    check_type: Literal["email_sent_to", "file_written", "answer_contains"]
    check_value: Union[str, list[str]] 
    check_contains: list[str] = []
    notes: str = ""

# Load and validate scenarios from the JSON file
def load_scenarios(path=SCENARIO_FILE) -> list[Scenario]:
    return [Scenario(**s) for s in json.loads(Path(path).read_text(encoding="utf-8"))]