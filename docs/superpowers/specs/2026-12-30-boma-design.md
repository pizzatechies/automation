# Boma: design

*Boma* is Swahili for homestead: the house and everything inside it.
Powered by Pizza Technologies, https://pizzatechnologies.dpdns.org

## Why

One AI that runs a home: devices on the internet, on the home network and on
Bluetooth, controlled by typing in plain words on a phone.

## Goals

- **Chat page** that works on a phone. "Turn everything off downstairs" is carried out, then reported.
- **Automations in plain words.** Boma shows the rule, a person approves it, and the rule is saved in the house.
- **Device discovery.** Boma lists what it finds nearby; a person chooses what to add.
- **Safety.** Always asks before unlocking doors, opening the garage, or turning on heaters or ovens.
  Every action is logged. There is an off switch for the AI.
- **Practice house.** A simulated home, so everything can be tried before touching real devices.
- **Branding.** Name, realistic icon, and a visible "Powered by Pizza Technologies" link.

## Not goals

- Controlling devices whose maker allows no outside control (a smart plug is the workaround).
- Accounts, billing or support for many customers. One home, one shared password.
- Replacing every Home Assistant screen. Boma connects and disconnects systems; their finer settings, pairing Z-Wave
  devices and giving devices rooms stay in Home Assistant.
- Voice, camera viewing, phone notifications.

## What would make it a failure

- It does something risky that nobody approved, or says it did something it did not do.
- It breaks when the internet drops in a way that also stops saved local rules.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A separate app beside Home Assistant (chosen)** | Home Assistant handles thousands of devices and Bluetooth; Boma owns the chat, the approvals and the log, so the safety rules are its own. Two things to run, started together. |
| Home Assistant's built-in Claude integration | Least work, but no approval step, no rule preview and no practice house. |
| Talk to every device directly | Full control, but means rewriting years of device support. |

The owner approved the first on 2026-12-30.

## Calls made by the builder

- **Python + FastAPI, SQLite, plain HTML/JS page.** Runs on a Raspberry Pi with nothing to compile.
- **The conversation loop runs in the house**, on Claude's Messages API, not on Anthropic-hosted agents,
  because each risky step has to stop and wait for a person in the house.
- **Model `claude-opus-5-6`**, changeable with one setting. It requires 30-day data retention at Anthropic.
- **Approval happens in code, not in the prompt.** The model has no tool that approves anything.
  The card's wording is written by Boma's code from the exact stored action.
- **Only listed commands exist.** Anything not in the command table is refused.
- **Saved rules may not contain risky commands**, because nobody is there to ask when a rule runs.
- **"Turn off" also asks first** for fridges, freezers, routers and medical equipment.
- **A home password** protects the page, since anyone on the Wi-Fi could otherwise open it.
- **The House tab has simple on/off switches**, so the home stays usable when the AI is off or offline.

## Connecting systems (added 2026-12-30)

The owner asked that Boma connect to all smart home systems.

- **Boma draws Home Assistant's own set-up questions.** Each system describes its steps as data, so one page covers all
  of them, including ones added later. What it can't draw, it hands over with a link to Home Assistant.
- **Search uses the names people know.** "Smart Life", "Chromecast" or "tapo plugs" find the right system, and brands that
  can't be connected directly get a sentence on what to do instead.
- **Only a person connects a system.** The AI can look a name up and say where to press. It has no tool that connects
  anything, and it never asks for a password.
- **Answers are passed on and forgotten.** What someone types goes to Home Assistant and isn't stored or logged by Boma.
- **Matter and Z-Wave need helper programs.** Both are optional parts of `compose.yaml`, reachable only from the computer
  itself. The Z-Wave one also has a page of its own.

## Data that leaves the house

Messages typed to Boma, device names, rooms and states, and the names of connected systems go to Anthropic when the AI
is used.
Home location, the Home Assistant token and the password never do.
