// The app's first screen: which home to open. It asks the app to do things by going to a boma-app: address.
// Kept to old JavaScript on purpose, so that a phone too old for Boma can still be told so.
"use strict";

// Addresses that stay inside the home, or inside a private network such as Tailscale.
function nearby(host) {
  if (host[0] === "[") return /^\[(::1\]|f[cd]|fe[89ab])/.test(host);
  const ip = /^(\d+)\.(\d+)\.\d+\.\d+$/.exec(host);
  if (!ip) return host.indexOf(".") < 0 || /\.(local|lan|home|internal|localdomain|home\.arpa|ts\.net)$/.test(host);
  const a = Number(ip[1]), b = Number(ip[2]);
  return a === 10 || a === 127 || (a === 192 && b === 168) || (a === 172 && b > 15 && b < 32) ||
    (a === 169 && b === 254) || (a === 100 && b > 63 && b < 128);
}

// What someone typed, as an address to open. Outside the home it has to be encrypted, or the password could be read.
function homeAddress(typed) {
  const text = typed.trim(), scheme = /^[a-z][a-z0-9+.-]*:\/\//i.exec(text);
  if (!text) throw new Error("Type your Boma’s address first.");
  let url;
  try { url = new URL(scheme ? text : "http://" + text); } catch (e) { url = null; }
  if (!url || !url.hostname || (url.protocol !== "http:" && url.protocol !== "https:")) {
    throw new Error("That doesn’t look like an address. It should look like 192.168.1.20:8800.");
  }
  const near = nearby(url.hostname);
  if (!near && !scheme) url.protocol = "https:";
  if (!near && url.protocol === "http:") {
    throw new Error("Outside your home, Boma’s address has to start with https://.");
  }
  const port = /^(\[[^\]]*\]|[^/:]*):\d/.test(scheme ? text.slice(scheme[0].length) : text);
  if (url.protocol === "http:" && !port) url.port = "8800";
  return url.origin;
}

if (typeof module !== "undefined") module.exports = { homeAddress };

if (typeof document !== "undefined") {
  const $ = (id) => document.getElementById(id);
  const PROBLEMS = {
    lost: "Can’t reach Boma there. Check that your phone is on your home Wi-Fi and that Boma is running.",
    stranger: "Something answered there, but it isn’t Boma. Check the address and the number after the colon.",
    unsafe: "That address isn’t secure, so Boma didn’t open it.",
  };
  const connect = (address) => {
    $("problem").textContent = "";
    $("go").disabled = true;
    $("go").textContent = "Connecting";
    location.href = "boma-app:connect?to=" + encodeURIComponent(address);
  };
  const show = () => {
    const said = new URLSearchParams(location.hash.slice(1)), to = said.get("to") || "";
    $("go").disabled = false;
    $("go").textContent = "Connect";
    if (to) $("address").value = to.replace(/^http:\/\//, "");
    $("problem").textContent = PROBLEMS[said.get("state")] || "";
    if (to && said.get("state") === "open") connect(to);
  };
  $("connect").addEventListener("submit", (event) => {
    event.preventDefault();
    try { connect(homeAddress($("address").value)); } catch (error) { $("problem").textContent = error.message; }
  });
  $("practice").addEventListener("click", () => { location.href = "boma-app:practice"; });

  if ("findLast" in Array.prototype && "structuredClone" in self && CSS.supports("height", "1dvh")) {
    addEventListener("hashchange", show);
    show();
    // Android 15's browser part can list the form as empty for screen readers when it changes during loading, and then
    // never looks again. Drawing it once more after loading makes it look.
    addEventListener("load", () => requestAnimationFrame(() => {
      $("connect").hidden = true;
      requestAnimationFrame(() => { $("connect").hidden = false; });
    }));
  } else {
    $("line").textContent = "This phone’s browser part is too old for Boma. Update Android System WebView and Chrome in the Play Store, or update iOS, then open Boma again.";
    $("connect").hidden = $("practice").hidden = document.querySelector(".or").hidden = true;
  }
}
