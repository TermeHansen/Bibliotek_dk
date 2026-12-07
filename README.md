

# Bibliotek (library)
[![Greptile: The War on Bugs](https://www.greptile.com/badge.svg)](https://www.greptile.com/?utm_source=oss_badge&utm_medium=readme&utm_campaign=greptile_for_open_source)

![image](https://user-images.githubusercontent.com/54498188/220741705-0e2aec42-e582-4161-ad13-d66e537c5272.png)
## Home Assistant custom integration for all public libraries in Denmark
## Installation
1. Add this repository to your HACS as a manual integration. when the integration is finished and stable, I will add it to HACS' default.
2. Download it in HACS
3. Restart your Home Assistant
## Configuration
All the configuration is done in GUI.

![image](https://user-images.githubusercontent.com/54498188/221042602-7aa01c03-5299-492a-bd38-0fc914b11c97.png)

1. Just add the integration on your integrationspage.
2. Fill the form with the needed and optional information (**required is bold**, optional is not):
- Name, added to the name of the integration, fx. "Faaborg-Midtfyn Bibliotekerne (Jacob Lindvig Henriksen)"
- **Municipality**, Home Assistant will try to determine this from the coordinates of your home zone
- **CPR - number / loannumber**
- **Pincode**
- Show Biblo / eReolen (e-books and audiobooks), boolean (default true)
- Show loans, boolean (default true)
- Show debts (fees), boolean (default true)
- Show reservations, boolean (default true)
- Update interval, minutes (default 60)

The show/hide toggles can be changed later from the integration's **Configure**
(options) dialog. Unticking one stops those sensors from being created.

### Security & Privacy

> [!TIP]
> If your library issues a separate library card number (*lånernummer*), prefer
> entering that instead of your CPR number so your CPR never enters Home
> Assistant.

- **Authenticated Encryption at Rest:** `user_id` and `pincode` are encrypted
  with AES-256-GCM before being saved in Home Assistant's config entry storage.
  - **Automatic keyfile / external key (default):** Leave the optional
    encryption passphrase blank for unattended restarts. A 256-bit key is
    stored with `0600` permissions in `/config/.storage/bibliotek_dk.key`, or
    you can supply your own key via the `BIBLIOTEK_DK_ENCRYPTION_KEY`
    environment variable or `configuration.yaml`:
    ```yaml
    bibliotek_dk:
      encryption_key: !secret bibliotek_dk_key
      # or key_file: /run/secrets/bibliotek_dk.key
    ```
  - **Passphrase mode (zero key on disk):** Supply an optional encryption
    passphrase during setup or **Reconfigure** to encrypt credentials with
    Scrypt (`n=2^16`) + AES-256-GCM without storing any key on disk. After each
    Home Assistant restart, either unlock in the built-in **Reauth** dialog or
    invoke the `bibliotek_dk.unlock` service from an external key escrow (such
    as Restate/Vault) to unlock all configured family accounts in RAM and allow
    adding new accounts with **Use unlocked RAM escrow passphrase**.
- **Multiple Family Accounts:** Add as many accounts as needed (**Add
  Integration -> Bibliotek**); each account gets isolated `<entry_id>_*`
  sensors and its own device, and `loans_card.yaml` / `dashboard.yaml` aggregate
  every configured family member automatically.
- **No CPR or Birthdate Leakage:** `ConfigEntry.unique_id` uses a keyed
  HMAC-SHA256 digest, sensor `unique_id`s use opaque `entry_id` prefixes (no
  unsalted MD5 of CPR), and logs/exceptions never include the CPR birthdate
  prefix.
- **Minimal Recorder PII:** Home `address`, `phone`, and `mail` attributes on
  the general library sensor are disabled by default (`expose_personal_info:
  false`) and can be opted into from setup or **Configure**.

## Usage
With this custom integration for [Home Assistant](https://www.home-assistant.io/) you will probably never be late again on your returns.
The integration creates these sensors:

- [General Library Sensor](#general-library-sensor)
- [Loans sensor](#loans-sensor)
- [Loans Overdue sensor](#loans-overdue-sensor)
- [Debts sensor](#debts-sensor)
- [Reservations sensor](#reservations-sensor)
- [Reservations Ready sensor](#reservations-ready-sensor)

All sensors support the `show_*` options above; disabled groups are not created.
All sensors for an account are grouped under a single device in Home Assistant.

### Biblo

Digital loans use DBC's Biblio LMS adapter when the library website enables
it. Your existing login and digital-loans setting are reused. Libraries that
have not switched continue to use the eReolen/Pubhub connection.

The general sensor's `digital_loans_quota` attribute contains Biblio's quotas
per organization. If the library shares one allowance between e-books and
audiobooks, `ebooks_quota` and `audiobooks_quota` are `null` rather than two
independent allowances. See [BIBLO.md](BIBLO.md) for verification and limitations.

Quota usage is reported by the API, not inferred from the active loan list.
The following attributes use the prefixes `ebooks`, `audiobooks` and `podcasts`:

| Suffix | Meaning |
|---|---|
| `_quota_used` / `_quota` | Concurrent quota consumption / maximum |
| `_period_quota_used` / `_period_quota` | Consumption / maximum for the configured period |
| `_quota_period` | Period as `{days, months}`, or `null` when unspecified |
| `_monthly_quota_used` / `_monthly_quota` | Period consumption / maximum, only when the period is exactly one month |

`ebooks`, `audiobooks` and the new `podcasts` attribute count active loans.
Existing `other_digital_loans` still includes podcasts and other types outside
e-books/audiobooks for compatibility; do not add it to `podcasts`.
The same quota suffixes with prefix `shared` describe a combined quota.
Missing values and per-format values for shared/multiple-organization quotas
are `null`; organizations are never summed. Raw `digital_loans_quota` remains
available. Failed quota requests retain the last successful values.

The **Biblo Status** card in `dashboard.yaml` displays concurrent quota usage
and monthly usage with separate e-book, audiobook and podcast columns. A `?`
means the value or period is not known. Quota-exempt loans can make active
loan counts higher than the displayed quota usage.

**Existing dashboards:** digital materials can now have `type: audiobook` or
`type: podcast` (e-books still use `epub`). If your template maps types to
icons, add these values and use `types.get(book.type, '📖')` instead of
`types[book.type]`. An unknown type otherwise breaks the whole loan list.
See the [copyable example](BIBLO.md#existing-dashboard-templates).

### Cards
`loans_card.yaml` is a drop-in card: one row per loan, across every configured
account, with the cover, title, author/type and "due in ...". It discovers the
Bibliotek sensors itself (from their attributes), so there is nothing to edit and
it keeps working when entities are renamed. Paste it into a dashboard (Add card →
Manual) or use `dashboard.yaml` as a starting point.

`dashboard.yaml` contains the complete masonry dashboard with Biblo status,
fees, loans, overdue loans, reservations and pickups. It includes individual
and bulk renewal controls and messages for empty lists or unavailable data.
It requires `auto-entities` and `template-entity-row`; no personal entity IDs,
custom theme or `browser_mod` are needed.

`loans_card_decluttering.yaml` is the same card as a
[decluttering-card](https://github.com/custom-cards/decluttering-card) template,
so you can pass a specific `entity` and `title`. (Home Assistant has no card
blueprints; decluttering-card is the community equivalent.)

Both need the HACS frontend cards `auto-entities` and `template-entity-row`; the
cover popup on tap additionally needs `browser_mod` (remove the `tap_action`
block if you do not use it).

### Renewing loans

For dashboard controls, paste `loans_card_renewal.yaml` into a Manual card.
It discovers all configured accounts automatically. Tap a loan marked
**Forny** to renew it, or **Forny alle** to renew the eligible physical loans
for that account. Both actions ask for confirmation. Digital loans and
physical loans the library marks as nonrenewable have no renewal action.
The account-level button appears when there are current or overdue loans,
independently of cached eligibility. It checks the current physical loans when
clicked and safely does nothing if the library permits no renewals.
The existing read-only/cover-popup cards remain available.

Illustration with synthetic example data (not a screenshot of an installed
Home Assistant card):

![Renewal card preview with individual and per-account actions](docs/images/renewal-card-preview.jpg)

`bibliotek_dk.renew_all_loans` needs only the `config_entry_id`. It reads a
fresh eligibility list directly from the physical library API before
requesting renewal, including overdue loans when the library permits them.
If that lookup fails, no renewal is sent. An account with no eligible loans
returns an empty `renewed` mapping without sending a renewal request.

```yaml
action: bibliotek_dk.renew_all_loans
data:
  config_entry_id: 0f1e2d3c4b5a69788796a5b4c3d2e1f0
```

Both renewal actions return per-loan statuses when called from a script or
automation with a response variable. A library may reject a loan even if it
was eligible a moment earlier (for example, someone just reserved it).
Partial successes refresh the sensors and retain each loan's result in the
response. If no requested loan is renewed, the action reports an error.

Physical loans can be renewed from an automation or the Developer Tools with the
`bibliotek_dk.renew_loans` service. It takes the `config_entry_id` and one or
more `loan_ids` (the `renew_id` attribute on each item of the loans sensor) and
returns the per-loan renewal status:

```yaml
service: bibliotek_dk.renew_loans
data:
  config_entry_id: 0f1e2d3c4b5a69788796a5b4c3d2e1f0
  loan_ids:
    - "1234567"
```

### General Library Sensor
A general sensor with "days to return" in state (based on the next loan) and:
  - Loans
  - Loans overdue
  - Reservations
  - Reservations ready for pickup
  - Debts
  - Your profile information and settings from the library
  - *eBooks*
  - *eBooks quota*
  - *Audiobooks*
  - *Audiobooks quota*
### Loans sensor
- A "Loans" sensor with number of loans as state and all available details on the materials (if supplied by the library):
  - Title
  - Creators
  - Type
  - Date of loan
  - Date of return
  - Whether the material is renewable
  - Link to the info on the website (bibliotek.dk work page for physical items,
    a bibliotek.dk ISBN search for eReolen items)
  - URL to the bookcover
### Loans Overdue sensor
Like the [Loans sensor](#loans-sensor), but only for loans past their return
date.
### Debts sensor
- A "Debts" sensor with the total outstanding amount as state, and per fee:
  - Title
  - Type
  - Date of the fee
  - Fee type
  - Fee amount
  - Link to the info on the website
  - URL to the bookcover
### Reservations sensor
Almost identical to the [Loans sensor](#loans-sensor) with these differences:
- Queue number
- Date of reservation
- Date of expiration
- Pick-up location
- ~~Date of loan~~
- ~~Date of return~~
- ~~Whether the material is renewable~~
### Reservations Ready sensor
Again almost identical to the prior [Reservations sensor](#reservations-sensor), but with these differences:
- Reservation number
- Date of available for pickup
- Date of last chance for pickup
- Pick-up location
- ~~Queue number~~

## Credits

This integration started out as a fork of
[J-Lindvig/Bibliotek_dk](https://github.com/J-Lindvig/Bibliotek_dk) by
Jacob Lindvig Henriksen. Thank you for the original work — this project would
not exist without it.
