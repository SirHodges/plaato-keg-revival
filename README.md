# Plaato Keg Revival

Use your Plaato Keg scale with Home Assistant again, without Plaato's servers.

The scale connects straight to Home Assistant over your own Wi-Fi. There is no
account, no cloud, no extra server and no firmware to flash.

> **Status: early release.** It is tested against a recording of a real scale
> (firmware 2.0.10a). Reports from other scales are very welcome.

## What you get

- How much is left, in litres and percent
- When something is being poured, and how much
- A label for what is in the keg
- The empty keg's weight, typed in or weighed for you
- A warning when the keg runs low
- An estimate of the days left
- Total poured and number of pours from this keg
- Temperature, weight, leak warning, Wi-Fi signal and connection

## What you need

- A Plaato Keg scale and its power supply
- Home Assistant 2025.10 or newer
- A 2.4 GHz Wi-Fi network that can reach Home Assistant

It does not support the Plaato Airlock.

## Install

**With HACS** (called Marketplace in newer versions of Home Assistant):

1. Add `https://github.com/SirHodges/plaato-keg-revival` as a custom
   repository, with the type **Integration**.
2. Download **Plaato Keg Revival**.
3. Restart Home Assistant.

**By hand:** copy the `custom_components/plaato_keg_revival` folder into the
`custom_components` folder next to your `configuration.yaml`, then restart.

## Connect the scale

1. In Home Assistant, go to **Settings > Devices & services > Add
   integration** and choose **Plaato Keg Revival**.
2. Give it a name and press **Submit**. You will see a host, a port and an auth
   token. Copy the token, then press **Submit** again.
3. Plug in the scale. Hold the yellow key, or a fridge magnet, over the reset
   hole for 5 seconds.
4. On your phone, join the Wi-Fi network called `PLAATO-` followed by letters
   and numbers. Stay connected if it warns there is no internet.
5. Open `http://192.168.4.1`.
6. Enter your Wi-Fi name and password, the host, the port and the token. Press
   **Apply**.

Within a minute, **Connection** turns on in Home Assistant. To see the host,
port and token again, open the integration's menu and choose **Reconfigure**.

Give Home Assistant a fixed address in your router. If its address changes,
the scale can't find it.

## Set up the keg

Do this once:

1. With nothing on the scale, press **Zero scale**.
2. Put an empty keg on it and press **Weigh empty keg**. If you don't have an
   empty one, type its weight into **Empty keg weight**. A 19 L Cornelius keg is
   usually a bit over 4 kg, and the exact weight is often stamped on it.
3. Set **Capacity** to the size of your keg.
4. Set **Liquid density** if you need to. Water is 1.000 kg/L. Most finished
   beer is close to 1.010.

For each new keg, put it on the scale, change **Contents** and press **Start
new keg**. That resets the totals and the days left estimate.

## Good to know

- **A pour** is a drop of 30 mL to 3 L while the scale says its weight is
  changing. Lifting the keg or leaning on it is ignored. Filling a very large
  jug in one go will lower the level but won't count as a pour.
- **Remaining** is unknown while no keg is on the scale.
- **Days left** appears after a day and at least half a litre.
- **Leak** comes from the water sensor built into the scale.
- Several scales work side by side. Add the integration once for each.

### Example: tell me when the keg runs low

```yaml
alias: Keg running low
triggers:
  - trigger: state
    entity_id: binary_sensor.keg_running_low
    from: "off"
    to: "on"
actions:
  - action: notify.notify
    data:
      message: >
        {{ states('text.keg_contents') }} is running low.
        About {{ states('sensor.keg_remaining') | round(1) }} L left.
```

## Is it safe?

- It never changes your scale. The only thing it sends back is a five byte "got
  it" reply. It contains no code to change settings, calibrate or update
  firmware.
- It only accepts connections from private network addresses, and only listens
  to a scale that has the token it made for you.
- It never sees your Wi-Fi password. You type that into the scale.
- It uses no outside services and installs no extra packages.
- The scale does not encrypt what it sends, so keep this on your home network.
  **Do not forward the port on your router.**

Removing the integration deletes its saved settings. Your scale isn't affected.

## Problems

| What you see | What to try |
|---|---|
| **Connection** stays off | Check the host, port and token with **Reconfigure**, then reset the scale and enter them again. Make sure your Wi-Fi is 2.4 GHz and isn't a guest network |
| The log mentions a token that isn't set up | The token on the scale has a typo |
| "Something else is using that port" | Use 1235 in Home Assistant and on the scale |
| Home Assistant runs in Docker without host networking | Publish the port, and use the Docker computer's address as the host |
| The amount left is off | Press **Zero scale** with nothing on it, then check with something of known weight |
| The scale's Wi-Fi network doesn't appear | Unplug it, hold the magnet in place, plug it in, and take the magnet away after a few seconds |

Still stuck? Open the device in Home Assistant, choose **Download
diagnostics**, and attach the file to a
[new issue](https://github.com/SirHodges/plaato-keg-revival/issues). The token
is removed from it.

## How it works

The scale speaks an old version of the Blynk protocol and lets you choose which
server it talks to. This integration is that server.

| File | What it does |
|---|---|
| `protocol.py` | Reads the scale's messages |
| `keg.py` | Works out what is in the keg, and spots pours |
| `server.py` | Accepts connections and turns strangers away |
| The rest | Home Assistant entities and settings |

To run the tests: `pip install -r requirements-test.txt`, then `pytest`.

## Thanks

- [Plaato](https://github.com/PLAATO-Technologies/plaato-keg), for publishing
  part of the scale's code when they ended the product
- [open-plaato-keg](https://github.com/sklopivo/open-plaato-keg) and
  [its active fork](https://github.com/DarkJaeger/open-plaato-keg), for working
  out the scale's messages and for the recording used in the tests

Other options: open-plaato-keg is a full server with a tap list and its own
apps, and supports the Airlock.
[ha-plaato-keg-local](https://github.com/brewers-social-club/ha-plaato-keg-local)
is another Home Assistant integration, in French, with a dashboard card and an
alarm for filling kegs. A scale can only talk to one of these at a time.

This is a community project. It isn't made or supported by Plaato.

Released under the [MIT License](LICENSE).
