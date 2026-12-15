"""Armazenamento simples em JSON (ids de cargos, canais e mensagens por servidor)."""
import json
import os
import shutil
import time


class Store:
    def __init__(self, directory: str):
        os.makedirs(directory, exist_ok=True)
        self.path = os.path.join(directory, "west_central.json")
        self.data: dict = {}
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.data = json.load(f)
        except FileNotFoundError:
            self.data = {}
        except json.JSONDecodeError:
            # arquivo corrompido: guarda uma cópia e começa limpo
            shutil.copy(self.path, f"{self.path}.corrompido-{int(time.time())}")
            self.data = {}

    def save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def guild(self, guild_id: int) -> dict:
        g = self.data.setdefault("guilds", {}).setdefault(str(guild_id), {})
        g.setdefault("roles", {})
        g.setdefault("channels", {})
        g.setdefault("messages", {})
        g.setdefault("clans", {})
        g.setdefault("setup_done", False)
        return g
