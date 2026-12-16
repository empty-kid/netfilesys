from dataclasses import dataclass

@dataclass
class StationConfig:
    host: str
    port: str
    secure: bool = True
    cert_verify: bool = False
    dsm_version: int = 6

TITAN_CONFIG = StationConfig(
    host = "titan.gml-team.ru",
    port = "5003",
)

CALYPSO_CONFIG = StationConfig(
    host = "10.32.0.32",
    port = "5001",
)


