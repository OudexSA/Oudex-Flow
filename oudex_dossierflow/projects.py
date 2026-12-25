"""One database per project, so that the data of two projects never mix.

The main project keeps the database of always, where it always was. Each other project has its own folder
in ``Projects``, with its database, its backups and its update state. ``projects.json`` only holds the
names and the last choice: a project is found by its folder, even when that file is lost.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Collection

MAIN = "main"
FOLDER = "Projects"
MAX_NAME = 40


@dataclass(frozen=True)
class Project:
    key: str
    name: str   # empty for a main project that has no name yet


def word_mark(word: str) -> str:
    """How the word of a project is kept. Capitals and spaces do not count; no word, no mark."""
    word = "".join(word.split()).casefold()
    return hashlib.sha256(word.encode("utf-8")).hexdigest() if word else ""


def published_name(published: dict[str, str], name: str, *, main: bool) -> str:
    """The published project that a project of this computer is. Under any other name, the main one is the first."""
    found = next((item for item in published if item.casefold() == name.strip().casefold()), "")
    return found or (next(iter(published), "") if main else "")


def is_locked(published: dict[str, str], opened: Collection[str], name: str, *, main: bool) -> bool:
    found = published_name(published, name, main=main)
    return bool(published.get(found)) and found.casefold() not in opened


class ProjectList:
    def __init__(self, main_db_path: str) -> None:
        self.main_db_path = str(main_db_path)
        self.folder = Path(main_db_path).parent / FOLDER
        self.file = Path(main_db_path).with_name("projects.json")

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        names = data.get("names")
        published, opened = data.get("published"), data.get("opened")
        return {
            "names": names if isinstance(names, dict) else {},
            "current": str(data.get("current") or MAIN),
            "published": published if isinstance(published, dict) else {},
            "opened": opened if isinstance(opened, list) else [],
        }

    @property
    def published(self) -> dict[str, str]:
        """The projects of the organisation, as the last manifest gave them: they are known without a network."""
        return self._load()["published"]

    @property
    def opened(self) -> list[str]:
        return self._load()["opened"]

    def set_published(self, published: dict[str, str]) -> None:
        data = self._load()
        if list(data["published"].items()) != list(published.items()):
            self._save({**data, "published": published})

    def published_name(self, project: Project) -> str:
        return published_name(self.published, project.name, main=project.key == MAIN)

    def is_locked(self, project: Project) -> bool:
        return is_locked(self.published, self.opened, project.name, main=project.key == MAIN)

    def open_with(self, name: str, word: str) -> bool:
        """Open a published project for good, if this is its word."""
        data = self._load()
        if word_mark(word) != data["published"].get(name):
            return False
        if name.casefold() not in data["opened"]:
            data["opened"].append(name.casefold())
            self._save(data)
        return True

    def _save(self, data: dict[str, Any]) -> None:
        partial = self.file.with_name(self.file.name + ".part")
        try:
            partial.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(partial, self.file)
        finally:
            partial.unlink(missing_ok=True)

    def path(self, key: str) -> str:
        return self.main_db_path if key == MAIN else str(self.folder / key / Path(self.main_db_path).name)

    def items(self) -> list[Project]:
        names = self._load()["names"]
        found = [Project(MAIN, str(names.get(MAIN) or ""))]
        if self.folder.is_dir():
            others = [item.name for item in self.folder.iterdir() if Path(self.path(item.name)).is_file()]
            found += sorted((Project(key, str(names.get(key) or key)) for key in others), key=lambda item: item.name.casefold())
        return found

    def current(self) -> Project:
        """The last one chosen, or the main one when it is gone."""
        chosen, found = self._load()["current"], self.items()
        return next((item for item in found if item.key == chosen), found[0])

    def select(self, key: str) -> None:
        self._save({**self._load(), "current": key})

    def _checked(self, name: str, key: str = "") -> str:
        name = " ".join(str(name or "").split())
        if not name or len(name) > MAX_NAME:
            raise ValueError("project_name_invalid")
        if any(item.name.casefold() == name.casefold() for item in self.items() if item.key != key):
            raise ValueError("project_name_taken")
        return name

    def rename(self, key: str, name: str) -> None:
        name = self._checked(name, key)
        data = self._load()
        data["names"][key] = name
        self._save(data)

    def create(self, name: str) -> str:
        """Prepare a project and return its key. Its database is made when it is opened."""
        name = self._checked(name)
        safe = re.sub(r"[^\w-]+", "_", name).strip("_") or "project"
        number = 1
        while (self.folder / f"{number:02d}_{safe}").exists():
            number += 1
        key = f"{number:02d}_{safe}"   # the number also avoids names that Windows keeps, such as CON
        (self.folder / key).mkdir(parents=True)
        data = self._load()
        data["names"][key] = name
        self._save(data)
        return key
