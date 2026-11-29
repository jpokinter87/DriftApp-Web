"""Contrôle du matériel au démarrage (27/11) : filet après une mise à jour du système.

Le 20/10, le noyau 6.12.109 a renuméroté les contrôleurs GPIO et l'encodeur a été perdu
en silence. On compare l'empreinte du matériel à la dernière connue bonne.
"""

import json

from core.hardware.hardware_fingerprint import comparer, relever, verifier

NOW = 1_800_000_000.0

BONNE = {
    "noyau": "6.12.75",
    "controleur_gpio": "gpiochip0",
    "encodeur": True,
    "capteur_45": True,
    "pico": True,
}


def _ems22(**kw):
    data = {"ts": NOW - 0.1, "status": "OK", "angle": 45.0, "gpio_chip": "gpiochip15"}
    data.update(kw)
    return data


class TestRelever:
    def test_tout_repond(self, tmp_path):
        port = tmp_path / "ttyACM0"
        port.touch()
        e = relever(_ems22(), str(port), "6.12.109", NOW)
        assert e == {
            "noyau": "6.12.109",
            "controleur_gpio": "gpiochip15",
            "encodeur": True,
            "capteur_45": True,
            "pico": True,
        }

    def test_demon_absent(self, tmp_path):
        e = relever(None, str(tmp_path / "ttyACM0"), "6.12.109", NOW)
        assert e["encodeur"] is False
        assert e["capteur_45"] is None
        assert e["controleur_gpio"] is None
        assert e["pico"] is False

    def test_encodeur_perime_ou_en_erreur(self):
        assert relever(_ems22(ts=NOW - 30), None, "k", NOW)["encodeur"] is False
        assert relever(_ems22(status="SPI ERROR"), None, "k", NOW)["encodeur"] is False

    def test_demon_sans_gpio(self):
        e = relever(_ems22(gpio_chip=None), None, "k", NOW)
        assert e["capteur_45"] is False
        assert e["pico"] is None

    def test_demon_mort_capteur_inconnu(self):
        # Audit croisé 29/11, constat M6 : fichier périmé = démon mort ; le
        # capteur 45° (lu par ce démon) ne peut pas être déclaré « répond ».
        assert relever(_ems22(ts=NOW - 120), None, "k", NOW)["capteur_45"] is None

    def test_ancien_demon_sans_la_cle(self):
        data = _ems22()
        del data["gpio_chip"]
        assert relever(data, None, "k", NOW)["capteur_45"] is None


class TestComparer:
    def test_sans_reference(self):
        assert comparer(None, BONNE)["etat"] == "ok"

    def test_identique(self):
        assert comparer(BONNE, dict(BONNE))["etat"] == "ok"

    def test_noyau_et_controleur_changes(self):
        v = comparer(BONNE, {**BONNE, "noyau": "6.12.109", "controleur_gpio": "gpiochip15"})
        assert v["etat"] == "changement"
        assert "6.12.75 → 6.12.109" in v["message"]
        assert "gpiochip0 → gpiochip15" in v["message"]
        assert "tout répond" in v["message"]

    def test_element_perdu(self):
        v = comparer(BONNE, {**BONNE, "noyau": "6.12.109", "capteur_45": False})
        assert v["etat"] == "panne"
        assert v["pannes"] == ["capteur_45"]
        assert "capteur 45°" in v["message"]
        assert "6.12.75 → 6.12.109" in v["message"]

    def test_plusieurs_pannes_nommees(self):
        v = comparer(BONNE, {**BONNE, "encodeur": False, "pico": False})
        assert "l'encodeur et le Pico (moteur) ne répondent plus" in v["message"]

    def test_element_revenu_silencieux(self):
        assert comparer({**BONNE, "pico": False}, BONNE)["etat"] == "ok"

    def test_inconnu_jamais_en_panne(self):
        v = comparer(BONNE, {**BONNE, "capteur_45": None, "controleur_gpio": None})
        assert v["etat"] == "ok"

    def test_jamais_vu_marcher_pas_en_panne(self):
        assert comparer({**BONNE, "pico": None}, {**BONNE, "pico": False})["etat"] == "ok"


class TestVerifier:
    def _verifier(self, tmp_path, ems22, now=NOW, noyau="6.12.75"):
        port = tmp_path / "ttyACM0"
        port.touch()
        return verifier(ems22, str(port), noyau, now, tmp_path / "ref.json")

    def test_premiere_fois_reference_ecrite(self, tmp_path):
        v = self._verifier(tmp_path, _ems22(gpio_chip="gpiochip0", ts=NOW))
        assert v["etat"] == "ok"
        ref = json.loads((tmp_path / "ref.json").read_text())
        assert ref["empreinte"]["encodeur"] is True

    def test_panne_ne_touche_pas_la_reference(self, tmp_path):
        self._verifier(tmp_path, _ems22(gpio_chip="gpiochip0", ts=NOW))
        avant = (tmp_path / "ref.json").read_text()

        v = self._verifier(tmp_path, _ems22(gpio_chip=None, ts=NOW))

        assert v["etat"] == "panne"
        assert (tmp_path / "ref.json").read_text() == avant

    def test_changement_garde_24h(self, tmp_path):
        self._verifier(tmp_path, _ems22(gpio_chip="gpiochip0", ts=NOW))

        v = self._verifier(tmp_path, _ems22(ts=NOW), noyau="6.12.109")
        assert v["etat"] == "changement"

        plus_tard = NOW + 3600
        v = self._verifier(tmp_path, _ems22(ts=plus_tard), now=plus_tard, noyau="6.12.109")
        assert v["etat"] == "changement"
        assert v["evenement_id"]

        lendemain = NOW + 25 * 3600
        v = self._verifier(tmp_path, _ems22(ts=lendemain), now=lendemain, noyau="6.12.109")
        assert v["etat"] == "ok"

    def test_reference_illisible_repart_de_zero(self, tmp_path):
        (tmp_path / "ref.json").write_text("{pas du json")
        assert self._verifier(tmp_path, _ems22(ts=NOW))["etat"] == "ok"

    # Audit croisé 29/11, constat M6.
    def test_inconnu_n_efface_pas_un_element_connu_bon(self, tmp_path):
        self._verifier(tmp_path, _ems22(gpio_chip="gpiochip0", ts=NOW))
        # config.json momentanément illisible : port du Pico inconnu.
        verifier(_ems22(gpio_chip="gpiochip0", ts=NOW), None, "6.12.75", NOW, tmp_path / "ref.json")
        ref = json.loads((tmp_path / "ref.json").read_text())
        assert ref["empreinte"]["pico"] is True

        v = verifier(
            _ems22(gpio_chip="gpiochip0", ts=NOW),
            str(tmp_path / "absent"),
            "6.12.75",
            NOW,
            tmp_path / "ref.json",
        )
        assert v["etat"] == "panne"
        assert v["pannes"] == ["pico"]

    def test_premier_demarrage_en_panne_puis_surveille_des_qu_il_marche(self, tmp_path):
        ref = tmp_path / "ref.json"
        absent = str(tmp_path / "absent")
        assert verifier(_ems22(ts=NOW), absent, "k", NOW, ref)["etat"] == "ok"
        self._verifier(tmp_path, _ems22(ts=NOW), noyau="k")  # Pico branché, il répond
        assert verifier(_ems22(ts=NOW), absent, "k", NOW, ref)["pannes"] == ["pico"]
