"""Check installation from the App Store with the real Supervisor scanner.

Run from the repository root (one command):

    docker run --rm --network none -v "${PWD}:/repo:ro" -w /repo --entrypoint python3 ghcr.io/home-assistant/amd64-hassio-supervisor:2026.11.1 -B -m unittest discover -s tests -p test_store.py -v
"""

import asyncio
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
import unittest


@unittest.skipUnless(find_spec("supervisor"), "Run in the Home Assistant Supervisor image")
class StoreTest(unittest.IsolatedAsyncioTestCase):
    async def test_repository_discovery_and_country_options(self):
        import voluptuous as vol

        from supervisor.apps.options import AppOptions
        from supervisor.store.data import StoreData
        from supervisor.store.repository import RepositoryCustom
        from supervisor.store.utils import get_hash_from_repository

        root = Path(__file__).resolve().parents[1]
        url = "https://github.com/TheUncas/ha-geo-block"
        repo_id = get_hash_from_repository(url)
        # Only the executor and read-only store state are needed for discovery.
        runtime = SimpleNamespace(
            run_in_executor=asyncio.to_thread,
            store=SimpleNamespace(repositories={}),
            updater=SimpleNamespace(channel="dev"),
            apps=SimpleNamespace(installed=[]),
        )
        self.assertTrue(await RepositoryCustom(runtime, url, root, repo_id).validate())
        apps = await StoreData(runtime)._read_apps_folder(root, repo_id)
        slug = f"{repo_id}_geo_block"
        self.assertEqual(list(apps), [slug])
        app = apps[slug]
        self.assertTrue((Path(app["location"]) / "Dockerfile").is_file())
        validate = AppOptions(runtime, app["schema"], app["name"], slug, resolve_secrets=False)
        self.assertEqual(validate(app["options"]), {
            "allowed_countries": [], "blocked_countries": [], "log_connections": False,
        })
        countries = {"blocked_countries": ["US", "de"]}
        self.assertEqual(validate(countries), countries)
        logging_only = {"blocked_countries": [], "log_connections": True}
        self.assertEqual(validate(logging_only), logging_only)
        both = {"blocked_countries": ["US"], "allowed_countries": ["de", "US"]}
        self.assertEqual(validate(both), both)
        allow_only = {"allowed_countries": ["fr"]}
        self.assertEqual(validate(allow_only), allow_only)
        with self.assertRaises(vol.Invalid):
            validate({"blocked_countries": ["USA"]})
        with self.assertRaises(vol.Invalid):
            validate({"blocked_countries": [], "allowed_countries": ["DEU"]})
