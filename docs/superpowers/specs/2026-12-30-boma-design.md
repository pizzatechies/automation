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
- Replacing Home Assistant's own screens for complicated device set-up.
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

## Data that leaves the house

Messages typed to Boma, and device names, rooms and states, go to Anthropic when the AI is used.
Home location, the Home Assistant token and the password never do.
