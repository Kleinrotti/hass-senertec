# Home Assistant integration for Senertec

Custom integration that reads the sensors of Senertec heating systems from the Senertec Dachsportal2.

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Kleinrotti&repository=hass-senertec&category=integration)

> [!NOTE]
> This is an unofficial community project. It is not affiliated with, endorsed by or supported by Senertec or Remeha.

## Table of Contents

- [About](#about)
- [Supported devices](#supported-devices)
- [Installation](#installation)
- [Configuration](#configuration)
- [Entities](#entities)
- [How data is updated](#how-data-is-updated)
- [Actions](#actions)
- [Examples](#examples)
- [Overriding productGroups.json](#overriding-productgroupsjson)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Updating](#updating)
- [Removal](#removal)

## About

This integration connects to your Senertec Dachsportal2 account and adds the sensors of your heating system to Home Assistant. It is read-only and only works with Dachsportal2 ready devices.

You can use it, for example, to:

- follow temperatures, power and operating hours over time
- get a notification when your heating system reports an error
- use the values of your heating system in your own automations

## Supported devices

- Senertec Dachs 0.8
- Senertec Dachs Gen2 F5.5
- Senertec Dachs InnoGen
- Remeha eLecta Ace 300

Other devices should work too if you [override the productGroups.json](#overriding-productgroupsjson) by adding the product group and datapoints of your device.

## Installation

You need:

- Home Assistant 2025.10.0 or newer
- an account for [Senertec Dachsportal2](https://dachsconnect.senertec.com)/[Remeha KWK-Connect](https://kwk-connect.remeha.de). Your account works on both sites, it uses the same backend.

To install the integration:

1. Go to **Settings > Marketplace** and search for `Senertec Energy System`, or use the button at the top of this page.
2. Select **Install**.
3. Restart Home Assistant if you are asked to.

The Marketplace is part of Home Assistant since version 2026.11. On older versions, install the integration through HACS instead. The button works for both.

## Configuration

1. Go to **Settings > Devices & services**.
2. Select **Add integration** and search for `Senertec`.
3. Enter your credentials and select your devices:

| Field | Description |
| --- | --- |
| E-Mail | E-mail address of your Dachsportal2 account |
| Password | Password of your Dachsportal2 account |
| Devices | Devices to add to Home Assistant, at least one is required |

To change the selected devices later, choose **Reconfigure** in the menu of the integration entry. Devices you deselect are removed from Home Assistant together with their entities.

### Options

You can change these options in the settings of the integration entry. They apply as soon as you save them.

| Option | Default | Range | Description |
| --- | --- | --- | --- |
| Poll interval | 10 minutes | 1–60 | How often data is fetched |
| Wait time | 5 seconds | 2–60 | How long to wait for the sensor values after requesting them |
| Sensor language | English | English, German | Language of the sensor names |

## Entities

Each selected device gets:

- **One sensor per datapoint**, for example temperatures, power, operating hours or the operating state. Which datapoints are requested depends on the product group of your device and is defined in [productGroups.json](custom_components/senertec/productGroups.json). The entity ID is `sensor.<serial>_<datapoint>`.
- **A "Current errors" sensor** with the active error codes, separated by commas. It is empty if there are no errors. The attributes contain the description, category, time and board of each error. The entity ID is `sensor.<serial>_errors`.

## How data is updated

The integration polls the Senertec cloud at the configured interval. For each device it connects, requests the datapoints and then waits for the values, which arrive through a websocket. Values that don't arrive within the wait time are shown as unavailable until the next successful update.

If a device can't be reached, the connection is tried three times, five seconds apart.

## Actions

### Poll now: `senertec.senertec`

Fetches new data immediately instead of waiting for the next interval. It has no parameters.

### Dump all available datapoints: `senertec.dump_datapoints`

Requests every datapoint your devices offer and returns them as a response. This helps you find datapoints for your own `productGroups.override.json`. Your sensors are not changed.

| Parameter | Default | Range | Description |
| --- | --- | --- | --- |
| `wait` | 60 seconds | 1–300 | How long to wait for the values |

To run it, go to **Settings > Tools > Actions** and select `Dump all datapoints`. Because so many datapoints are requested at once, some may be missing from the result. In that case, try a longer wait time.

## Examples

Send a notification when the heating system reports an error. Replace `123456789` with the serial number of your device:

```yaml
alias: Heating system error
triggers:
  - trigger: state
    entity_id: sensor.123456789_errors
    not_to:
      - ""
      - unknown
      - unavailable
actions:
  - action: notify.persistent_notification
    data:
      title: Heating system error
      message: "{{ state_attr('sensor.123456789_errors', 'translation') }}"
```

## Overriding productGroups.json

The file `productGroups.json` defines which datapoints are requested for each product group. It is replaced on every update, so don't edit it directly. Use an override file instead:

1. Create the folder `senertec` in your `/config` folder.
2. Create the file `productGroups.override.json` in it, for example:

   ```json
   {
     "dachs08": ["IM028", "FM049", "BM001"]
   }
   ```

3. Reload the integration.

A product group in your override file replaces the shipped entry completely. Groups you don't mention are left untouched. The file survives updates of the integration.

The product group of your device is shown as `Type` in the device selection, both during setup and when you reconfigure the integration. The format of the file is described in the [py-senertec documentation](https://github.com/Kleinrotti/py-senertec?tab=readme-ov-file#filtering-recommended).

If your device was not supported and works with your override, please [open an issue](https://github.com/Kleinrotti/hass-senertec/issues) so it can be added globally.

## Known limitations

- The integration is read-only, you can't control your heating system with it.
- It needs an internet connection and depends on the Senertec cloud, there is no local access.
- Sensors are created when the integration starts. A datapoint that did not arrive at that time only gets a sensor after you reload the integration.

## Troubleshooting

### `exception.notconnected` or "Could not connect to any selected device"

The Senertec cloud most likely has no connection to your heating system at the moment. If this only happens occasionally, you can ignore it, because the integration tries again at the next interval. If it keeps happening, check the internet connection of your heating system and whether it is online in the Senertec portal.

### Some sensors are unavailable

Their values did not arrive in time. Increase the wait time in the [options](#options). If sensors are missing completely, reload the integration afterwards.

### Repair "No sensor configuration for ..."

There is no entry for the product group of your device. Add one as described in [Overriding productGroups.json](#overriding-productgroupsjson).

### Reporting a problem

Please attach this information to your [issue](https://github.com/Kleinrotti/hass-senertec/issues):

- **Diagnostics**: choose **Download diagnostics** in the menu of the integration entry. Your e-mail address, password and serial numbers are not included.
- **Debug log**: enable debug logging on the page of the integration, wait for an update and disable it again. Check the log for personal data before you post it.

## Updating

Read the [release notes](https://github.com/Kleinrotti/hass-senertec/releases) before you update. Restart Home Assistant afterwards.

## Removal

1. Go to **Settings > Devices & services**, open the Senertec integration and delete its entry.
2. Go to **Settings > Marketplace** and open `Senertec Energy System`.
3. Open the three dots menu and select **Uninstall**. On Home Assistant 2026.10 or older, remove it in HACS instead and restart Home Assistant.
4. If you created an override file, delete the folder `/config/senertec`.
