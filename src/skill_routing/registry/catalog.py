"""Progressive disclosure: read only metadata until activate()."""
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Metadata:
    name: str
    description: str
    path: Path
    digest: str

class Catalog:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.skills = {}
        for file in sorted(self.root.glob("*/SKILL.md")):
            if not file.resolve().is_relative_to(self.root) or file.is_symlink() or file.parent.is_symlink():
                raise ValueError("skill path escapes registry")
            raw = file.read_bytes()
            parts = raw.decode("utf-8").split("---",2)
            if len(parts)!=3 or parts[0].strip():
                raise ValueError(f"invalid frontmatter: {file}")
            meta = yaml.safe_load(parts[1])
            name, desc = meta["name"],meta["description"]
            if not isinstance(name,str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",name) or name!=file.parent.name:
                raise ValueError("invalid skill name")
            if not isinstance(desc,str) or not desc.strip() or len(desc)>600 or name in self.skills:
                raise ValueError("invalid or duplicate description")
            self.skills[name] = Metadata(name,desc,file,sha256(raw).hexdigest())
        if not self.skills:
            raise ValueError("empty catalog")

    def names(self):
        return list(self.skills)

    def read(self,name):
        m=self.skills[name]
        return {"name":m.name,"description":m.description}

    def search(self,query):
        tokens=query.casefold().split()
        rows=[]
        for name,m in self.skills.items():
            text=(name+" "+m.description).casefold()
            score=sum(t in text for t in tokens)
            if score:
                rows.append((-score,name))
        return [self.read(n) for _,n in sorted(rows)]

    def activate(self,name):
        m=self.skills[name]
        raw=m.path.read_bytes()
        if sha256(raw).hexdigest()!=m.digest:
            raise ValueError("catalog changed during execution")
        return raw.decode("utf-8").split("---",2)[2].strip()

    def fingerprint(self):
        return sha256("\n".join(f"{n}:{m.digest}" for n,m in self.skills.items()).encode()).hexdigest()
