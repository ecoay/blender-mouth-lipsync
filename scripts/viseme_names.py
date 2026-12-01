"""Standard mouth shape-key names and lip-sync mappings.

CC4 / iClone names must match exactly for Character Creator facial profiles
and for the Charley3D mapping below.
"""

# Reallusion CC4 / iClone lip-sync visemes
CC4 = [
    "Open",
    "AE",
    "Ah",
    "B_M_P",
    "Ch_J",
    "EE",
    "Er",
    "F_V",
    "Ih",
    "K_G_H_NG",
    "Oh",
    "R",
    "S_Z",
    "T_L_D_N",
    "Th",
    "W_OO",
]

# ARKit-style mouth keys (same mesh, additional blocks)
ARKIT = [
    "jawOpen",
    "mouthClose",
    "mouthFunnel",
    "mouthPucker",
    "mouthSmile",
    "mouthSmileLeft",
    "mouthSmileRight",
    "mouthFrownLeft",
    "mouthFrownRight",
    "mouthStretchLeft",
    "mouthStretchRight",
    "mouthDimpleLeft",
    "mouthDimpleRight",
    "mouthPressLeft",
    "mouthPressRight",
    "mouthLowerDownLeft",
    "mouthLowerDownRight",
    "mouthUpperUpLeft",
    "mouthUpperUpRight",
    "mouthRollLower",
    "mouthRollUpper",
    "mouthShrugLower",
    "mouthShrugUpper",
    "mouthLeft",
    "mouthRight",
]

# Typical jaw degrees baked into each CC4 / shared key (0 = lips can fully close).
# Used when building a TeethJaw driver: rot = sum(key_value * radians(angle)).
CC4_JAW_DEG = {
    "Open": 20,
    "AE": 10,
    "Ah": 13,
    "B_M_P": 0,
    "Ch_J": 4,
    "EE": 4,
    "Er": 5,
    "F_V": 5,
    "Ih": 6,
    "K_G_H_NG": 7,
    "Oh": 10,
    "R": 4,
    "S_Z": 2,
    "T_L_D_N": 5,
    "Th": 5,
    "W_OO": 3,
    "jawOpen": 20,
}

# Charley3D / OVR viseme id -> CC4 or ARKit shape-key name
CHARLEY_OVR_TO_KEY = {
    "sil": "mouthClose",
    "PP": "B_M_P",
    "FF": "F_V",
    "TH": "Th",
    "DD": "T_L_D_N",
    "kk": "K_G_H_NG",
    "CH": "Ch_J",
    "SS": "S_Z",
    "nn": "T_L_D_N",
    "RR": "R",
    "aa": "Ah",
    "E": "EE",
    "ih": "Ih",
    "oh": "Oh",
    "ou": "W_OO",
}

# Rhubarb mouth cues A-H and X (rest) -> CC4 / ARKit keys
RHUBARB_TO_KEY = {
    "A": "B_M_P",       # closed (P, B, M)
    "B": "T_L_D_N",     # slightly open consonants / default
    "C": "AE",          # open
    "D": "Ah",          # wide open
    "E": "EE",          # slightly rounded / wide
    "F": "W_OO",        # puckered (W, OO)
    "G": "F_V",         # teeth on lip (F, V)
    "H": "Th",          # tongue (L, Th) — also usable for T_L_D_N
    "X": "mouthClose",  # idle / rest
}

CHARLEY_ADDON_MODULE = "bl_ext.user_default.iocgpoly_lip_sync"


if __name__ == "__main__":
    print("CC4", len(CC4), *CC4)
    print("ARKit", len(ARKIT), *ARKIT)
    print("Charley OVR map")
    for k, v in CHARLEY_OVR_TO_KEY.items():
        print(f"  {k} -> {v}")
    print("Rhubarb map")
    for k, v in RHUBARB_TO_KEY.items():
        print(f"  {k} -> {v}")
