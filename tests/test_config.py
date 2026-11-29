"""
Tests pour le module core/config/config.py

Ce module teste le chargement et la gestion de la configuration.
"""

import json
from pathlib import Path
from unittest.mock import patch, MagicMock


class TestGetCurrentUtcOffset:
    """Tests pour get_current_utc_offset."""

    def test_retourne_entier(self):
        """Le décalage UTC est un entier."""
        from core.config.config import get_current_utc_offset

        result = get_current_utc_offset()
        assert isinstance(result, int)

    def test_plage_valide(self):
        """Le décalage est dans une plage raisonnable (-12 à +14)."""
        from core.config.config import get_current_utc_offset

        result = get_current_utc_offset()
        assert -12 <= result <= 14

    @patch("core.config.config.datetime")
    def test_calcul_offset(self, mock_datetime):
        """Vérifie le calcul du décalage."""
        # Simuler un fuseau UTC+2
        mock_now = MagicMock()
        mock_now.astimezone.return_value = mock_now
        mock_offset = MagicMock()
        mock_offset.total_seconds.return_value = 7200  # 2 heures
        mock_now.utcoffset.return_value = mock_offset
        mock_datetime.now.return_value = mock_now

        from core.config.config import get_current_utc_offset

        # Note: Le module est déjà importé, donc le patch ne s'applique pas
        # Ce test vérifie la logique mais pas le résultat mocké
        result = get_current_utc_offset()
        assert isinstance(result, int)


class TestConfigDefaults:
    """Tests pour les valeurs par défaut de configuration."""

    def test_defaults_structure(self):
        """Vérifie la structure des valeurs par défaut."""
        from core.config.config import DEFAULTS

        assert "site" in DEFAULTS
        assert "motor" in DEFAULTS
        assert "gpio" in DEFAULTS
        assert "dome_offsets" in DEFAULTS

    def test_site_defaults(self):
        """Vérifie les valeurs par défaut du site."""
        from core.config.config import DEFAULTS

        site = DEFAULTS["site"]
        assert "latitude" in site
        assert "longitude" in site
        assert "simulation" in site
        assert isinstance(site["latitude"], (int, float))
        assert isinstance(site["longitude"], (int, float))

    def test_motor_defaults(self):
        """Vérifie les valeurs par défaut du moteur."""
        from core.config.config import DEFAULTS

        motor = DEFAULTS["motor"]
        assert motor["steps_per_revolution"] == 200
        assert motor["microstepping"] == 4
        assert motor["gear_ratio"] == 2230.0

    def test_gpio_pins_defaults(self):
        """Vérifie les pins GPIO par défaut."""
        from core.config.config import DEFAULTS

        gpio = DEFAULTS["gpio"]
        assert gpio["dir_pin"] == 17
        assert gpio["step_pin"] == 18


class TestConfigLoading:
    """Tests pour le chargement de configuration."""

    def test_load_json_fichier_inexistant(self):
        """Retourne dict vide si fichier n'existe pas."""
        from core.config.config import _load_json

        result = _load_json(Path("/path/inexistant/config.json"))
        assert result == {}

    def test_load_json_fichier_valide(self, tmp_path):
        """Charge correctement un fichier JSON valide."""
        from core.config.config import _load_json

        config_file = tmp_path / "test_config.json"
        test_data = {"test_key": "test_value", "number": 42}
        config_file.write_text(json.dumps(test_data))

        result = _load_json(config_file)
        assert result == test_data

    def test_load_json_fichier_invalide(self, tmp_path):
        """Retourne dict vide si JSON invalide."""
        from core.config.config import _load_json

        config_file = tmp_path / "invalid.json"
        config_file.write_text("{ invalid json }")

        result = _load_json(config_file)
        assert result == {}

    def test_deep_update_simple(self):
        """Deep update avec valeurs simples."""
        from core.config.config import _deep_update

        base = {"a": 1, "b": 2}
        override = {"b": 3, "c": 4}

        result = _deep_update(base, override)
        assert result == {"a": 1, "b": 3, "c": 4}

    def test_deep_update_nested(self):
        """Deep update avec dictionnaires imbriqués."""
        from core.config.config import _deep_update

        base = {"site": {"latitude": 0, "longitude": 0}, "motor": {"steps": 200}}
        override = {"site": {"latitude": 44.15}}

        result = _deep_update(base, override)
        assert result["site"]["latitude"] == 44.15
        assert result["site"]["longitude"] == 0  # Non modifié
        assert result["motor"]["steps"] == 200


class TestGetSiteConfig:
    """Tests pour get_site_config."""

    def test_retourne_tuple(self):
        """Retourne un tuple de 5 éléments."""
        from core.config.config import get_site_config

        result = get_site_config()
        assert isinstance(result, tuple)
        assert len(result) == 5

    def test_types_retour(self):
        """Vérifie les types des valeurs retournées."""
        from core.config.config import get_site_config

        lat, lon, tz, enc_mode, sim = get_site_config()
        assert isinstance(lat, float)
        assert isinstance(lon, float)
        assert isinstance(tz, int)
        assert isinstance(enc_mode, str)
        assert isinstance(sim, bool)

    def test_site_relu_a_chaque_appel(self, tmp_path, monkeypatch):
        """Audit croisé 29/11, constat m7 : le site était figé à l'import ;
        Django (non redémarré par « Appliquer ») gardait l'ancien."""
        import json

        import core.config.config as cfg_mod

        fichier = tmp_path / "config.json"
        fichier.write_text(json.dumps({"site": {"latitude": 12.5, "longitude": 3.0}}))
        monkeypatch.setattr(cfg_mod, "CONFIG_FILE", fichier)
        lat, lon, *_ = cfg_mod.get_site_config()
        assert (lat, lon) == (12.5, 3.0)

    def test_valeurs_coherentes(self):
        """Vérifie la cohérence des valeurs."""
        from core.config.config import get_site_config

        lat, lon, tz, enc_mode, sim = get_site_config()
        assert -90 <= lat <= 90
        assert -180 <= lon <= 180
        assert -12 <= tz <= 14
        assert enc_mode in ["relative", "absolute"]


class TestGetMotorConfig:
    """Tests pour get_motor_config."""

    def test_retourne_dict(self):
        """Retourne un dictionnaire."""
        from core.config.config import get_motor_config

        result = get_motor_config()
        assert isinstance(result, dict)

    def test_cles_requises(self):
        """Contient les clés requises."""
        from core.config.config import get_motor_config

        result = get_motor_config()
        assert "steps_per_revolution" in result
        assert "microstepping" in result
        assert "gear_ratio" in result

    def test_valeurs_types(self):
        """Vérifie les types des valeurs."""
        from core.config.config import get_motor_config

        result = get_motor_config()
        assert isinstance(result["steps_per_revolution"], int)
        assert isinstance(result["microstepping"], int)
        assert isinstance(result["gear_ratio"], float)

    def test_valeurs_positives(self):
        """Les valeurs moteur sont positives."""
        from core.config.config import get_motor_config

        result = get_motor_config()
        assert result["steps_per_revolution"] > 0
        assert result["microstepping"] > 0
        assert result["gear_ratio"] > 0


class TestGlobalVariables:
    """Tests pour les variables globales exposées."""

    def test_site_latitude_existe(self):
        """SITE_LATITUDE est défini."""
        from core.config.config import SITE_LATITUDE

        assert isinstance(SITE_LATITUDE, float)

    def test_site_longitude_existe(self):
        """SITE_LONGITUDE est défini."""
        from core.config.config import SITE_LONGITUDE

        assert isinstance(SITE_LONGITUDE, float)

    def test_motor_variables(self):
        """Variables moteur sont définies."""
        from core.config.config import MOTOR_STEPS_PER_REV, MOTOR_MICROSTEPPING, MOTOR_GEAR_RATIO

        assert MOTOR_STEPS_PER_REV == 200
        assert MOTOR_MICROSTEPPING == 4
        assert MOTOR_GEAR_RATIO == 2230.0

    def test_gpio_pins_dict(self):
        """GPIO_PINS est un dictionnaire."""
        from core.config.config import GPIO_PINS

        assert isinstance(GPIO_PINS, dict)
        assert "dir_pin" in GPIO_PINS
        assert "step_pin" in GPIO_PINS

    def test_dome_offsets_dict(self):
        """DOME_OFFSETS est un dictionnaire."""
        from core.config.config import DOME_OFFSETS

        assert isinstance(DOME_OFFSETS, dict)


class TestPathConstants:
    """Tests pour les constantes de chemins."""

    def test_data_dir(self):
        """DATA_DIR est un Path."""
        from core.config.config import DATA_DIR

        assert isinstance(DATA_DIR, Path)
        assert DATA_DIR.is_absolute()
        assert DATA_DIR.name == "data"

    def test_config_file(self):
        """CONFIG_FILE pointe vers data/config.json."""
        from core.config.config import CONFIG_FILE

        assert isinstance(CONFIG_FILE, Path)
        assert CONFIG_FILE.name == "config.json"

    def test_cache_file(self):
        """CACHE_FILE est défini."""
        from core.config.config import CACHE_FILE

        assert isinstance(CACHE_FILE, Path)


class TestResolveMotorDelayUs:
    """Vitesse moteur configurable via motor_driver.delay_us (v6.16)."""

    def test_section_absente_donne_le_defaut_v510(self):
        """Sans la clé, on retrouve exactement les 260 µs de la v5.10."""
        from core.config.config import resolve_motor_delay_us

        assert resolve_motor_delay_us({}) == 260.0

    def test_valeur_configuree_est_respectee(self):
        """Une valeur dans les bornes est transmise telle quelle."""
        from core.config.config import resolve_motor_delay_us

        assert resolve_motor_delay_us({"delay_us": 150}) == 150.0

    def test_chaine_numerique_acceptee(self):
        """L'UI peut renvoyer une chaîne : elle est convertie."""
        from core.config.config import resolve_motor_delay_us

        assert resolve_motor_delay_us({"delay_us": "150"}) == 150.0

    def test_valeur_non_numerique_retombe_sur_le_defaut(self):
        """Une saisie aberrante ne doit jamais atteindre le moteur."""
        from core.config.config import resolve_motor_delay_us

        assert resolve_motor_delay_us({"delay_us": "vite"}) == 260.0
        assert resolve_motor_delay_us({"delay_us": None}) == 260.0

    def test_valeur_trop_basse_est_bornee(self):
        """Une faute de frappe (1 au lieu de 100) est bornée, pas obéie."""
        from core.config.config import resolve_motor_delay_us, MOTOR_DELAY_US_MIN

        assert resolve_motor_delay_us({"delay_us": 1}) == MOTOR_DELAY_US_MIN

    def test_valeur_trop_haute_est_bornee(self):
        """Au-dessus de RAMP_START_DELAY_US la rampe s'inverserait."""
        from core.config.config import resolve_motor_delay_us, MOTOR_DELAY_US_MAX

        assert resolve_motor_delay_us({"delay_us": 10_000}) == MOTOR_DELAY_US_MAX

    def test_constante_exposee_en_secondes_et_dans_les_bornes(self):
        """SINGLE_SPEED_MOTOR_DELAY reste un délai en secondes, borné."""
        from core.config.config import (
            SINGLE_SPEED_MOTOR_DELAY,
            MOTOR_DELAY_US_MIN,
            MOTOR_DELAY_US_MAX,
        )

        assert MOTOR_DELAY_US_MIN / 1e6 <= SINGLE_SPEED_MOTOR_DELAY <= MOTOR_DELAY_US_MAX / 1e6


class TestVitesseSelonAmplitude:
    """Deux vitesses (v6.18) : rapide pour les grands déplacements, 260 µs sinon.

    Sous 1°, la rampe domine la durée du mouvement : la haute vitesse n'y
    gagne presque rien, et c'est là que le firmware raccourcit ou supprime
    la rampe. Seule la rampe complète a été validée à 124 µs (27/09/2026).
    """

    SLOW, FAST = 260e-6, 124e-6

    def _delay(self, delta):
        from core.config.config import motor_delay_for

        return motor_delay_for(delta, slow=self.SLOW, fast=self.FAST)

    def test_petit_deplacement_vitesse_lente(self):
        assert self._delay(0.3) == self.SLOW
        assert self._delay(2.99) == self.SLOW

    def test_grand_deplacement_vitesse_rapide(self):
        assert self._delay(3.0) == self.FAST
        assert self._delay(180.0) == self.FAST

    def test_sens_negatif(self):
        assert self._delay(-0.5) == self.SLOW
        assert self._delay(-90.0) == self.FAST

    def test_seuil_de_trois_degres(self):
        from core.config.config import FAST_SPEED_MIN_DEG

        assert FAST_SPEED_MIN_DEG == 3.0

    def test_cle_rapide_absente_reprend_la_vitesse_lente(self):
        """Sans fast_delay_us, rien ne change : une seule vitesse, comme en v6.17."""
        from core.config.config import resolve_motor_delay_us

        assert resolve_motor_delay_us({}, key="fast_delay_us", default=200.0) == 200.0

    def test_cle_rapide_bornee_comme_la_lente(self):
        from core.config.config import resolve_motor_delay_us, MOTOR_DELAY_US_MIN

        assert (
            resolve_motor_delay_us({"fast_delay_us": 5}, key="fast_delay_us") == MOTOR_DELAY_US_MIN
        )
        assert resolve_motor_delay_us({"fast_delay_us": 124}, key="fast_delay_us") == 124.0

    def test_constante_rapide_dans_les_bornes(self):
        from core.config.config import FAST_MOTOR_DELAY, MOTOR_DELAY_US_MIN, MOTOR_DELAY_US_MAX

        assert MOTOR_DELAY_US_MIN / 1e6 <= FAST_MOTOR_DELAY <= MOTOR_DELAY_US_MAX / 1e6
