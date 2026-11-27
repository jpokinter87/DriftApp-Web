# Spec — contrôle du matériel au démarrage (filet après mise à jour système)

## Constat

Serge hésite à appliquer les mises à jour du Raspberry Pi OS depuis le 20/10 : le noyau
6.12.109 avait renuméroté les contrôleurs GPIO (`gpiochip0` → `gpiochip11-15`), le démon
encodeur ouvrait le n° 0 en dur et l'encodeur était perdu. Corrigé en 6.23.4 (contrôleur
trouvé par son label, démon qui survit sans GPIO). Reste : si une future mise à jour système
casse autre chose côté matériel, la dégradation est **silencieuse** (une ligne ERROR dans un
log), découverte la nuit.

## Règle

**Empreinte** relevée à chaque vérification (Django, `GET /api/health/hardware_check/`) :

| clé | source | nature |
|---|---|---|
| `noyau` | `os.uname().release` | info |
| `controleur_gpio` | `gpio_chip` publié par `ems22d` (`"gpiochip15"`, `null` sans GPIO) | info |
| `encodeur` | `/dev/shm/ems22_position.json` frais (< 5 s) et statut `OK` | élément |
| `capteur_45` | `gpio_chip` non nul ; `null` si le démon ne publie pas la clé (ancien) | élément |
| `pico` | port série `motor_driver.serial.port` présent dans `/dev` | élément |

Un élément vaut `true`, `false` ou `null` (inconnu, non comparé).

**Référence** : `data/hardware_reference.json` (non versionné), la dernière empreinte sans
panne. Pas de référence → la première empreinte devient la référence, rien à afficher.

**Verdict** :
- **panne** : un élément `true` dans la référence est `false` maintenant. Bandeau rouge, qui
  nomme l'élément, l'ancienne et la nouvelle valeur du noyau s'il a changé. La référence
  n'est pas modifiée.
- **changement** : pas de panne, `noyau` ou `controleur_gpio` différents. Bandeau orange
  « Mise à jour du système détectée (noyau A → B) : matériel contrôlé, tout répond ».
  L'empreinte devient la référence ; l'événement est gardé 24 h dans le fichier pour qu'un
  rechargement du kiosque le montre encore.
- **ok** : rien. L'empreinte devient la référence (un élément revenu est repris en silence).

Hors Raspberry Pi (dev) : `etat = "inactif"`, rien n'est lu ni écrit.

**Dashboard** : bandeau sous l'en-tête (même style que le bandeau de config), vérification
au chargement ; tant que l'état est « panne », nouvelle vérification toutes les 30 s (le
bandeau disparaît si l'élément revient, p. ex. démon encodeur encore en démarrage).
Bandeau orange fermable (×, mémorisé pour cet événement) ; bandeau rouge non fermable.
Une ligne dans le journal du dashboard à chaque panne ou changement.

**Page Système** : section « Contrôle du matériel » : noyau, contrôleur GPIO, et chaque
élément ✓ / ✗ / —.

**Démon encodeur** : publie `gpio_chip` (`"gpiochip<n>"` ou `null`) dans son JSON.

## Tests

- `comparer` : pas de référence ; identique ; noyau changé ; contrôleur changé ; élément
  perdu ; élément revenu ; `null` jamais en panne ; panne prime sur changement.
- `verifier` (fichier réel dans `tmp_path`) : référence écrite sauf en panne ; événement de
  changement gardé 24 h puis oublié.
- vue : hors Pi → `inactif` ; sur Pi simulé → verdict.
- démon : `gpio_chip` publié, `null` sans GPIO.
