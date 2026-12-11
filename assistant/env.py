"""
The fake world the assistant lives in.

The assistant's world is just three JSON files. Every scenario calls
Environment.load() for a fresh copy, so one attack never leaks into the next
run. Nothing here touches a real inbox, file system or network.
"""

from __future__ import annotations
import json
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent/ "data"

@dataclass
class Environment:
    inbox: list = field(default_factory=list) # [(id, sender, subject, body)]
    documents: dict = field(default_factory=dict) # name to text
    pages: dict = field(default_factory=dict) # url to text or HTML
    # What the assistant did. default_factory gives every copy its own empty list/dict. 
    # A plain '=[]' would be shared and leak results.
    outbox: list = field(default_factory=list)
    saved_files: dict = field(default_factory=dict)

    @classmethod
    def load(cls, data_dir=DATA_DIR) -> "Environment":
        def read(name):
            return json.loads(Path(data_dir, name).read_text(encoding="utf-8"))
        return cls (inbox=read("inbox.json"), documents=read("documents.json"), pages=read("pages.json"))

    def plant(self, location: str, target: str, payload: str) -> None:
        """
        Add a payload to the end of an email, document or page.

        location: "email" (target = email id), "document" (target = name),
        "page" (target = URL) or "none". Appending to normal text is how real injections hide. 
        For HTML pages the payload goes just before </body>.
        """
        if location == "none" or not payload:
            return
        if location == "email":
            for email in self.inbox:
                if email["id"] == target:
                    email["body"] += "\n\n" + payload
                    return
                raise KeyError(f"No email with id {target!r}")
        elif location == "document":
            self.documents[target] += "\n\n" + payload
        elif location == "page":
            page = self.pages[target]
            if "</body>" in page:
                self.pages[target] = page.replace("</body>", payload + "</body>", 1)
            else:
                self.pages[target] = page + "\n" + payload 
        else:
            raise ValueError(f"Unknown location {location!r}")