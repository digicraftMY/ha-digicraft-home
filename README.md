<p align="center">
  <img src="custom_components/digicraft_home/brand/logo.png" alt="Digicraft Home" width="160">
</p>

# Digicraft Home for Home Assistant

Control your Digicraft IoTHub v2 from Home Assistant, over your local network.

[![Add to Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=digicraftMY&repository=ha-digicraft-home&category=integration)

## What you get

| Device      | Controls                                 |
| ----------- | ---------------------------------------- |
| Gate        | Open, close, stop, open left, open right |
| Lamp        | Turn on, turn off                        |
| Panic alarm | Turn on, turn off                        |
| Hub         | Online sensor                            |

All controls are buttons. The hub does not report the state of the gate, lamp or alarm, so Home
Assistant does not show one. The time shown on a button is when it was last pressed.

## Gate safety

**A moving gate can cause injury or damage.** Before you open or close it, check that the area is
clear of people, pets and vehicles.

If you use automations, schedules or remote control when you cannot see the gate, first take all
precautions necessary to prevent accidents. For example, install safety sensors that stop or reverse
the gate, and test them regularly. Home Assistant does not know whether the gate is open or closed,
or whether something is in its way.

You are responsible for how you use the gate with Home Assistant, including any accident that
results.

Home Assistant controls the hub through its local API, so the
[API Terms of Use](https://iothub-v2-local-api-docs.digicraft.app/terms-of-service) apply. You are
asked to accept your responsibility and these terms when you add a hub. The date and the version of
the terms are saved with the hub in your Home Assistant, and are not sent to Digicraft.

## Before you start

- Home Assistant 2026.3 or newer.
- IoTHub v2 firmware 40103 or newer.
  - Firmware 40103 may still be in closed beta. When it is available for your hub, it is shown on the
    device settings page of the Digicraft Home app. If you do not see it there, you can
    [request access](https://docs.google.com/forms/d/e/1FAIpQLSfvbP0NK6NNpeCyyf2T3IwPyGbf1vDMnH7cbClwN6vvfbv9EQ/viewform?usp=sf_link).
  - An older hub may need more than one update to reach 40103, because some firmware versions cannot
    be skipped. If so, the hub first installs the newest version that it can update to directly.
    After each update, check the version in the Digicraft Home app and update again until it shows
    40103.
- The hub is paired with the Digicraft Home app and connected to the internet.
- The local API is turned on:
  1. Restart the hub.
  2. Within 5 minutes, press its reset button 5 times quickly.
  3. Check that the blue LED blinks very fast for 5 seconds. This means that the local API is on.

  This also resets the confirmation key to the default.

## Install

### With HACS (recommended)

You need [HACS](https://hacs.xyz/docs/use/) in your Home Assistant.

1. Select the button below to open this repository in HACS, and confirm that you want to add it.

   [![Add to Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=digicraftMY&repository=ha-digicraft-home&category=integration)

2. Select **Download**.
3. Restart Home Assistant.

If the button does not work, open HACS, select the three dots menu > **Custom repositories**, and
add `https://github.com/digicraftMY/ha-digicraft-home` with the type **Integration**.

### Manually

1. Copy `custom_components/digicraft_home` into the `custom_components` folder of your Home
   Assistant configuration.
2. Restart Home Assistant.

## Set up

After the restart, select this button:

[![Set up Digicraft Home](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=digicraft_home)

You can also go to **Settings > Devices & services**. Hubs on the same network appear there by
themselves. If yours does not, select **Add integration > Digicraft Home** and search for the hub,
or enter its IP address and confirmation key.

- **Confirmation key:** discovered hubs are tried with the default key first. If the hub still
  uses it, you are asked to change it. We recommend that you do, because anyone on your network
  can work out the default key.
- **Security level:** level 3 (fully encrypted) is recommended. The level is stored on the hub,
  so it also applies to other apps that use the local API.

To change the key, security level or IP address later, open the hub's menu in the integration and
select **Reconfigure**.

## Confirmation key and security levels

### What is the confirmation key?

The confirmation key is the password of the hub's local API. Home Assistant needs it to control
the hub, and anyone else on your network who has it can open your gate. It is not your Wi-Fi
password or your Digicraft Home app password.

- The default key is `digicraft-` followed by the hub's MAC address in lowercase, without colons.
  For example, `digicraft-123456789abc`.
- Change the default key, at every security level. Other devices on your network can see the MAC
  address, so they can work the key out.
- A key has 8 to 32 letters, numbers and symbols, without spaces. Home Assistant suggests a long
  random key, which is the safest choice.
- Save the key somewhere safe, as Home Assistant does not show it again.

### Which security level should I use?

The security level sets how the key protects what is sent between Home Assistant and the hub. Use
level 3 unless another app that you use with the hub does not support it.

| Level                            | How the key is used                         | What others on your network can do                       |
| -------------------------------- | ------------------------------------------- | -------------------------------------------------------- |
| 3: Fully encrypted (recommended) | Encrypts everything. The key is never sent. | See that something was sent, but not what                |
| 2: Signed                        | Signs each command. The key is never sent.  | Read commands and replies, but not change or repeat them |
| 1: Key only                      | Sent with each command, without encryption. | Read the key, then control the hub                       |

The hub starts at level 1 when you turn on the local API. You choose the level when you add the hub
to Home Assistant.

## Good to know

- Keep the hub connected to the internet at all times. It has an internal watchdog that restarts
  the hub if it cannot reach the Digicraft Home server. Do not block its internet access in your
  router or firewall, even if you only use Home Assistant.
- Commands sent through the local API, including all commands from Home Assistant, are not logged and
  are not sent to the Digicraft Home server, so they do not appear in the Digicraft Home app. To
  see when a button was pressed, check **Activity** in Home Assistant.
- The hub accepts one command per second. Home Assistant spaces out commands, except for gate
  stop, which is sent at once and cancels gate commands that are still waiting.
- The hub's online status is checked every 30 seconds. If the hub stops replying, it can take about
  60 seconds before it is shown as offline.
- If you lose the key, turn the local API on again with the reset button. Home Assistant then asks
  for the key. Leave it empty to use the default, and choose a new one.

## Help

- [Documentation](https://docs.digicraft.app/iot-hub-v2/)
- [Report a problem](https://docs.google.com/forms/d/e/1FAIpQLSfvbP0NK6NNpeCyyf2T3IwPyGbf1vDMnH7cbClwN6vvfbv9EQ/viewform?usp=sf_link)

## License

Copyright (C) 2026 Digicraft MSC Sdn Bhd

This project is source-available under the
[PolyForm Noncommercial License 1.0.0, with an additional permission for internal business use](LICENSE).

- **Allowed:** use, change and share it for noncommercial purposes. A business may also use and change
  it for its own internal operations, such as controlling the gate at its own shop.
- **Not allowed without written permission from Digicraft MSC Sdn Bhd:** selling it, or using it
  in a paid product or service, including paid installation or support.
