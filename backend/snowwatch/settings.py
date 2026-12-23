"""Runtime settings, read from the environment (and `.env` in development)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from snowwatch import __version__

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # The repo-root .env (what the README describes), then one in the working
    # directory, which wins if both exist.
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), extra="ignore")

    env: str = "dev"
    data_dir: Path = REPO_ROOT / "data"
    db_path: Path | None = None
    config_dir: Path = REPO_ROOT / "config"
    static_dir: Path | None = None

    # Sent in the User-Agent; NWS asks for contact details.
    nws_contact: str = "snowwatch (self-hosted)"

    # The public Open-Meteo API's free daily limit (weighted calls, UTC day).
    open_meteo_daily_budget: int = 10_000
    # A self-hosted Open-Meteo server (docker-compose.yml's `openmeteo` service, e.g.
    # http://openmeteo:8080). Set, it answers every forecast and elevation request and
    # only ensembles use the public API. Empty = everything uses the public API.
    open_meteo_url: str = ""
    # When the self-hosted server fails, retry a saved location's requests once on the
    # public API (while today's public budget has room).
    open_meteo_fallback: bool = True
    # The server's volume, mounted read-only (docker-compose.yml): what the ensemble
    # downloader (`openmeteo-ensembles`, milestone 1b) has written there.
    open_meteo_data_dir: Path = Path("/openmeteo")
    # Where ensembles come from, with OPEN_METEO_URL set (docs/OPEN-METEO-PLAN.md, 1b):
    # public = the public API, as milestone 1; shadow = the public API, and each run also
    # asks the server and records how they compare; local = the server, for each system
    # whose downloaded run is fresh, and the public API for the rest.
    open_meteo_ensembles: Literal["public", "shadow", "local"] = "public"
    # Both default from OPEN_METEO_URL (see _local_defaults); an explicit value wins.
    max_locations: int = 25
    site_spacing_s: float = 20.0
    stale_after_h: float = 12.0

    # Healthchecks.io ping URLs (optional): one check for forecast runs, one for backups.
    healthchecks_run_url: str = ""
    healthchecks_backup_url: str = ""

    # The owner password that unlocks the Manage page (at least 12 characters).
    # Empty = Manage is off; locations are managed with `snowwatch locations`.
    owner_password: str = ""
    # The site's public address, e.g. https://snow.example.com (used to check that
    # owner requests come from the site itself when a proxy rewrites the Host header).
    public_url: str = ""
    # Trust CF-Connecting-IP / X-Forwarded-For for the visitor's address (rate limits).
    # Turn on only behind Cloudflare or a reverse proxy that sets them.
    trusted_proxy: bool = False
    # An email for push services (the VAPID contact). Falls back to NWS_CONTACT.
    contact_email: str = ""
    # Web Push alerts: `snowwatch push keys` prints a pair. Empty = push is off.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    # The git commit this build came from (set by the Docker build), shown in About.
    git_commit: str = ""
    # Most push subscriptions the server keeps (one per device).
    push_max_subscriptions: int = 500
    # Most disk the map tile cache may use; the oldest-used tiles go first.
    tiles_max_mb: int = 2000
    # One server to fetch every proxied map tile from in place of the real hosts:
    # {TILES_UPSTREAM}/{layer}/{z}/{x}/{y}, layer being otm, esri, sat, labels, pistes,
    # gibs/<GIBS layer>/<day> or dem (the e2e tests' stand-in, e2e/tiles_fixture.py).
    # Empty = the real hosts (snowwatch/tiles.py).
    tiles_upstream: str = ""
    # The app's own estimates: the map's start zones and runouts, and the Backcountry
    # tab's weather-loading grade (docs/ARCHITECTURE.md, the two exceptions), for every
    # visitor: on (each browser accepts its warning once) or off for the whole site.
    hazard_index: Literal["on", "off"] = "on"

    @field_validator("hazard_index", mode="before")
    @classmethod
    def _on_off(cls, v: object) -> object:
        """on/off, also as true/false, 1/0 or yes/no; "public" and "owner" from before it
        was for everyone both mean on."""
        if isinstance(v, bool):
            return "on" if v else "off"
        if isinstance(v, str):
            w = v.strip().lower()
            if w in ("on", "true", "1", "yes", "public", "owner"):
                return "on"
            if w in ("off", "false", "0", "no"):
                return "off"
        return v

    @field_validator("open_meteo_ensembles", mode="before")
    @classmethod
    def _lower(cls, v: object) -> object:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("open_meteo_url", "tiles_upstream", mode="after")
    @classmethod
    def _no_trailing_slash(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @model_validator(mode="after")
    def _local_defaults(self) -> Settings:
        """With a self-hosted server, forecasts cost nothing: no pause between locations
        and up to 50 of them (public ensembles stay within the daily limit), unless
        SITE_SPACING_S or MAX_LOCATIONS says otherwise."""
        if self.local_open_meteo:
            if "site_spacing_s" not in self.model_fields_set:
                self.site_spacing_s = 0.0
            if "max_locations" not in self.model_fields_set:
                self.max_locations = 50
        return self

    @property
    def ensemble_mode(self) -> Literal["public", "shadow", "local"]:
        """OPEN_METEO_ENSEMBLES, which needs OPEN_METEO_URL (public without one)."""
        return self.open_meteo_ensembles if self.local_open_meteo else "public"

    @property
    def local_open_meteo(self) -> bool:
        """Whether a self-hosted Open-Meteo server is configured (OPEN_METEO_URL)."""
        return bool(self.open_meteo_url)

    @property
    def static_root(self) -> Path | None:
        """Where the built frontend is: STATIC_DIR, or frontend/build when it exists."""
        if self.static_dir is not None:
            return self.static_dir
        default = REPO_ROOT / "frontend" / "build"
        return default if (default / "index.html").exists() else None

    @property
    def database(self) -> Path:
        return self.db_path or self.data_dir / "snowwatch.db"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def heartbeat_path(self) -> Path:
        """Touched by the worker every 30 s; its health check reads the age."""
        return self.data_dir / "worker.heartbeat"

    @property
    def osm_path(self) -> Path:
        """Ski runs, lifts and peaks for the map (see snowwatch/osm.py)."""
        return self.data_dir / "osm" / "ski.geojson"

    @property
    def osm_labels_path(self) -> Path:
        """Rivers, creeks and lakes named over imagery (see snowwatch/osmlabels.py)."""
        return self.data_dir / "osm" / "labels.geojson"

    @property
    def zones_path(self) -> Path:
        """Every avalanche forecast zone in the map's box (see snowwatch/avalanche_zones.py)."""
        return self.data_dir / "avalanche" / "zones.geojson"

    @property
    def obs_path(self) -> Path:
        """Recent Mountain Information Network reports (see snowwatch/observations.py)."""
        return self.data_dir / "avalanche" / "observations.geojson"

    @property
    def nwac_obs_path(self) -> Path:
        """Recent observations from NWAC's observations page (see snowwatch/nwac_obs.py)."""
        return self.data_dir / "avalanche" / "nwac-observations.geojson"

    @property
    def stations_path(self) -> Path:
        """Every snow station in the map's box (see snowwatch/stations.py)."""
        return self.data_dir / "stations" / "stations.json"

    @property
    def resort_stations_path(self) -> Path:
        """Ski areas' and avalanche centers' weather stations (see resort_stations.py)."""
        return self.data_dir / "stations" / "resort.json"

    @property
    def resort_days_path(self) -> Path:
        """The same stations' last five days, for the Observed tab."""
        return self.data_dir / "stations" / "resort-days.json"

    @property
    def resort_sites_path(self) -> Path:
        """Which stations those are: NOAA's station lists, read weekly."""
        return self.data_dir / "stations" / "sites.json"

    @property
    def past_dir(self) -> Path:
        """Hourly analyses of observations for the past days (see snowwatch/pastgrids.py)."""
        return self.data_dir / "past"

    @property
    def median_dir(self) -> Path:
        """SNOTEL's median snow water by day of the year (see snowwatch/swemedian.py)."""
        return self.data_dir / "median"

    @property
    def ground_dir(self) -> Path:
        """Snow on the ground by day and each location's bands (see snowwatch/ground.py)."""
        return self.data_dir / "ground"

    @property
    def outlook_dir(self) -> Path:
        """GEFS's ensemble-average pressure past the forecast (see snowwatch/outlook.py)."""
        return self.data_dir / "outlook"

    @property
    def longrange_dir(self) -> Path:
        """ECMWF's weeks and months ahead against the usual (see snowwatch/longrange.py)."""
        return self.data_dir / "longrange"

    @property
    def overlays_dir(self) -> Path:
        """ATES ratings the owner supplies, as KMZ, KML or GeoJSON (see snowwatch/overlays.py)."""
        return self.data_dir / "overlays"

    @property
    def sat_dir(self) -> Path:
        """Recent satellite scenes for the map (see snowwatch/maps/sat.py)."""
        return self.data_dir / "sat"

    @property
    def tiles_dir(self) -> Path:
        """Cached map tiles (see snowwatch/tiles.py)."""
        return self.data_dir / "tiles"

    @property
    def precip_dir(self) -> Path:
        """Precipitation frames for the map (see snowwatch/precip.py)."""
        return self.data_dir / "precip"

    @property
    def map_work_dir(self) -> Path:
        """The map renderer's working files: model grids, cached downloads, snow totals
        as numbers (see snowwatch/maps/render.py)."""
        return self.data_dir / "maps"

    @property
    def user_agent(self) -> str:
        """Sent to every upstream service. No personal details."""
        return f"snowwatch/{__version__} (self-hosted snow forecast)"

    @property
    def contact_user_agent(self) -> str:
        """Sent only to the National Weather Service, which asks for contact details."""
        return f"snowwatch/{__version__} ({self.nws_contact})"


@lru_cache
def get_settings() -> Settings:
    return Settings()
