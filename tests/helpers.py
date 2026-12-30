from boma.house import Device


def device(id, name=None, state="off", room="Hall", floor="Downstairs", device_class=None, **details):
    return Device(id=id, name=name or id.split(".")[1].replace("_", " ").capitalize(), kind=id.split(".")[0],
                  room=room, floor=floor, state=state, details=details, device_class=device_class)
