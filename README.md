<p align="center"><img src="boma/web/icons/boma-512.png" width="160" alt="Boma's icon: a clay house with a fire burning in its hearth"></p>

<h1 align="center">Boma</h1>

<p align="center">The AI that looks after your home.<br>
Powered by <a href="https://pizzatechnologies.dpdns.org"><b>Pizza Technologies</b></a></p>

Boma is Swahili for homestead: the house and everything in it. Tell it what you want in your own words, from any phone
on your home Wi-Fi, and it does it.

- "Turn everything off downstairs"
- "When Amina gets home after dark, turn on the hall light for ten minutes"
- "Have you found any new devices?"

<p align="center">
<img src="docs/images/house.png" width="250" alt="The House tab, with windows that glow where lights are on">
<img src="docs/images/ask.png" width="250" alt="Boma asking for an OK before it unlocks the front door">
<img src="docs/images/rules.png" width="250" alt="A saved rule, written out in plain words">
<img src="docs/images/connect.png" width="250" alt="The list of systems to connect, from Philips Hue to Z-Wave">
</p>

## What it can control

Boma works through [Home Assistant](https://www.home-assistant.io), free software that runs on a computer in your home.
If Home Assistant can control a device, Boma can too. That covers most Wi-Fi, Bluetooth, Zigbee, Z-Wave and Matter
brands: Philips Hue, Tuya and Smart Life, TP-Link Tapo, Google Nest, Amazon Echo, SmartThings, Samsung, LG, Sonos and over
a thousand more. To find yours, open the House tab and press **Connect a system**.

Boma can use lights, switches, plugs, fans, heating and cooling, blinds, garage doors and gates, locks, TVs and
speakers, robot vacuums, washing machine programs, remotes, buttons, scenes, sirens, humidifiers, water valves and alarms.
It can read sensors and the weather.

Some things it can't do:

- **No connection.** A device with no Wi-Fi, Bluetooth or other radio can't be reached. A smart plug often solves that.
- **Makers that block other apps.** Some brands only work with their own app. The search says so for the well-known ones.
- **Google Home and Alexa** are remote controls, like Boma. Connect each brand to Boma directly instead. Their speakers do
  connect.
- **Set up by file.** Some older systems can only be set up by editing a file in Home Assistant. The search marks these.

**[Try the live demo](https://pizzatechnologies.dpdns.org/apps/boma/)** in your browser. It is a practice house, and it reads
simple requests without the AI.

## Try it with the practice house

You don't need any devices for this. You need [Docker](https://docs.docker.com/get-docker/).

```bash
cp .env.example .env
```

Put your Claude key in `.env` after `ANTHROPIC_API_KEY=`. You can get one at
[platform.claude.com](https://platform.claude.com). Without a key everything works except the chat. Set your time zone
there too.

```bash
docker compose up --build boma
```

Boma prints a password. Open `http://localhost:8800` and sign in with it. On a Mac or Windows, first turn on host
networking in Docker Desktop (Settings, Resources, Network).

<details>
<summary>Without Docker</summary>

You need Python 3.12 or later.

```bash
pip install .
```

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

```bash
python -m boma
```

</details>

## Connect your real home

Use a computer that stays on, such as a Raspberry Pi or a small Linux PC. Bluetooth needs Linux, because Docker on a Mac
or Windows can't reach the Bluetooth radio.

1. Start both programs.

   ```bash
   docker compose up --build -d
   ```

2. Open `http://<that computer's address>:8123` and make your Home Assistant account. Already have Home Assistant? Set `HOME_ASSISTANT_URL` in `.env` to its address and start only `boma`.
3. In Home Assistant, open your profile, then Security, then Long-lived access tokens, and create one. Use an
   administrator's account.
4. Put the token in `.env` after `HOME_ASSISTANT_TOKEN=`, then restart Boma.

   ```bash
   docker compose up -d boma
   ```

5. Open `http://<that computer's address>:8800` on your phone. From the browser's menu, choose Add to Home Screen. Or
   install the Boma app and type that address in it.
6. On the House tab, press **Connect a system** and search for each brand you have. Boma asks for what it needs, such as a
   code from the device or your account with its maker. Then give the devices rooms in Home Assistant.

To see the password again:

```bash
docker compose exec boma cat /data/password.txt
```

**Name plugs after what is plugged into them.** Boma knows to be careful with "Heater plug" or "Fridge plug". It can't
know what is behind "Plug 3".

## Matter, Zigbee and Z-Wave

These need something extra before you press Connect a system. If you run Home Assistant OS, it adds the helper programs
itself, so skip the commands here.

- **Matter.** Start the helper, then choose Matter in Boma. The address it asks for is already filled in. Your router needs
  IPv6 turned on. Devices that use Thread also need a Thread border router, such as a Google Nest Hub or HomePod mini.

  ```bash
  docker compose --profile matter up -d
  ```

- **Zigbee.** Plug in a Zigbee USB stick, restart Home Assistant and choose Zigbee in Boma. Nothing else to run.
- **Z-Wave.** Plug in a Z-Wave USB stick, find its name with the first command, and put the full name in `.env` after
  `ZWAVE_STICK=`. Then start the helper.

  ```bash
  ls /dev/serial/by-id/
  ```

  ```bash
  docker compose --profile zwave up -d
  ```

  Open `http://<that computer's address>:8091`. In its settings, set the serial port to `/dev/zwave`, create the security
  keys, turn on the server under Home Assistant, and turn on a password, because anyone on your Wi-Fi can open that page.
  Then choose Z-Wave in Boma. New Z-Wave devices are paired in Home Assistant, which shows a code to check.

## Phone apps

The Android and iPhone apps open the Boma in your home, or a practice house that works without internet. They need Android
7 or iOS 16, or newer. Signing in and everything else is the same as in the browser.

To build them, first make the pages that go inside:

```bash
pip install . && python scripts/build_phone_web.py
```

- **Android** (`phone/android`): run `./gradlew assembleRelease`, then sign the APK with Pizza Technologies' key using
  `apksigner`. The key isn't in this repository.
- **iPhone** (`phone/ios`): needs a Mac with Xcode. Run `xcodegen`, open `Boma.xcodeproj`, choose your Apple team and
  press Run.

The [Android](.github/workflows/android-app.yml) and [iPhone](.github/workflows/iphone-app.yml) workflows build each app
without signing it, and use it on virtual phones.

## Bluetooth

Home Assistant uses the computer's own Bluetooth, which reaches about one room. For the rest of the house, put
[Bluetooth proxies](https://esphome.io/projects/?type=bluetooth) around it. They are small, cheap boards that pass
Bluetooth on over Wi-Fi. New devices show up under Found nearby.

## What it will and won't do by itself

The AI only suggests. Code that the AI can't change decides what is allowed.

| | |
|---|---|
| Does straight away | Lights, music, blinds, fans, vacuums, locking doors, normal temperatures |
| Asks you first | Unlocking or opening doors, garages and gates, turning off an alarm, turning on heaters and ovens, turning off fridges, routers and medical devices, opening water valves, sounding a siren, running scenes, scripts and buttons, saving or deleting a rule, adding a device |
| Never | Puts any of those risky steps in a rule that runs by itself, or changes automations you made in Home Assistant |

Each OK works once and runs out: after 5 minutes for a device, 24 hours for anything else. The Log tab shows everything
that was done and who did it. The AI switch at the top turns the AI off, and your saved rules keep running.

Rules are stored in Home Assistant, so they work when the internet is down and even when Boma is off.

## Good to know

- **Safety.** Don't rely on Boma for smoke alarms, medical equipment or anything where a mistake could hurt someone.
- **Privacy.** When you chat, your message and the names, rooms and states of your devices go to Anthropic, which makes
  Claude. So do the names of the systems you connected. The model Boma uses by default requires Anthropic to keep that data
  for 30 days. Your password, your Home Assistant token and what you type when you connect a system are never sent. The
  other tabs send nothing.
- **Cost.** Boma and Home Assistant are free. Claude is billed by use, per message, to your own account. For cheaper
  messages, change `BOMA_MODEL` in `.env`. You can set a monthly limit in the Claude Console.
- **Keep it at home.** Boma is made for your home network. Don't open its port to the internet. To use it while you're
  out, connect to your home through a VPN such as Tailscale or WireGuard.
- **One password.** Everyone who has it can use Boma and approve things.

## For developers

```bash
pip install -e '.[dev]' && pytest
```

`scripts/test-with-home-assistant.sh` installs a real Home Assistant with pretend devices in a throwaway folder and runs
the tests against it. The design is in [docs/superpowers/specs](docs/superpowers/specs/2026-12-30-boma-design.md).

`python scripts/build_demo.py <folder>` builds the browser demo from `boma/web` and `demo`. It keeps its own copy of the
house and safety rules in JavaScript, and `tests/test_demo.py` checks that both copies give the same answers. The website
serves it from `apps/boma/` in the [`pizzatech`](https://github.com/pizzatechies/pizzatech) repository.

The font is Bricolage Grotesque, under the [SIL Open Font License](boma/web/fonts/LICENSE-bricolage.txt).
