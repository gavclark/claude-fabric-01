"""Where each layer lives. The same layout is used locally and in OneLake."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Lake:
    """Root folder of each lakehouse: a local path or an ``abfss://`` address."""

    control: str
    landing: str
    bronze: str
    silver: str

    @classmethod
    def local(cls, root: str) -> "Lake":
        """Return a lake with every lakehouse under one local folder."""
        names = ("control", "landing", "bronze", "silver")
        return cls(**{name: f"{root}/lh_{name}" for name in names})

    def landing_folder(self, entity: str) -> str:
        """Folder that holds every landed batch of an entity."""
        source, name = entity.split(".")
        return f"{self.landing}/Files/{source}/{name}"

    def table(self, layer: str, entity: str) -> str:
        """Path of an entity's Delta table in ``bronze`` or ``silver``."""
        source, name = entity.split(".")
        return f"{getattr(self, layer)}/Tables/{source}/{name}"

    def audit_table(self, name: str) -> str:
        """Path of an audit table."""
        return f"{self.control}/Tables/audit/{name}"
