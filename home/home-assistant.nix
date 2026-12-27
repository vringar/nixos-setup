# Home Assistant for the house lights. The IKEA KAJPLATS bulbs speak Matter over
# Thread, so three services cooperate: otbr-agent bridges the Thread mesh to the
# LAN through a Connect ZBT-2, rs-matter-server is the Matter controller, and Home
# Assistant drives both. The Govee H6641 is controlled over the LAN and needs
# "LAN Control" switched on in the Govee app.
#
# Public at assistant.home.zabka.it through Caddy (./caddy.nix), so its login is
# exposed to the internet. Port 8123 itself is open to the LAN and tailnet only.
#
# The ZBT-2 must carry OpenThread RCP firmware. Home Assistant only flashes that
# itself on Home Assistant OS, so it is done by hand with
# universal-silabs-flasher (--profile zbt2).
{lib, ...}: let
  # The link the Pi actually uses: Matter and Thread bind to exactly one. Switch
  # to "enu1u1u1" if it ends up on a cable.
  lan = "wlan0";
  thread = "wpan0";
  rsMatterServer = import ../apps/rs-matter-server {sources = import ../npins;};
  # Only for the firewall: Home Assistant keeps its own copy, set in its UI.
  haPort = 8123;
  # Bulbs that dim with the sun, see python_scripts/follow_sun.py, and the slider
  # that holds each one's level after sunset. A new bulb has to be added here.
  # Bulbs, not their groups: after a wall switch they come online seconds apart,
  # and a group is on as soon as the first one is.
  roomBulbs = slider: bulbs: lib.genAttrs bulbs (_: "input_number.${slider}");
  sunLamps =
    roomBulbs "living_room_night_level" [
      "light.living_room_first_light_bulb_inner_lamp"
      "light.living_room_second_lightbulb_inner_lamp"
      "light.living_room_first_lightbulb_outer_lamp"
      "light.outer_lamp_second_bulb"
    ]
    // roomBulbs "hallway_night_level" [
      "light.hallway_floor_lamp_1"
      "light.hallway_hallway_lampe_2"
      "light.hallway_hallway_lamp_3"
      "light.hallway_hallway_second_fixture_lamp_1"
      "light.hallway_hallway_second_fixture_lamp_2"
      "light.hallway_hallway_second_fixture_lamp_3"
    ];
  followSun = data: {
    action = "python_script.follow_sun";
    data = {lamps = sunLamps;} // data;
  };
  nightLevel = room: {
    name = "${room} night level";
    icon = "mdi:brightness-4";
    min = 5;
    max = 100;
    unit_of_measurement = "%";
  };
  house = {
    allowedTCPPorts = [haPort];
    allowedUDPPorts = [
      4002 # Govee devices answer discovery and status queries here
      5353 # mDNS, for Matter and Thread discovery
    ];
  };
in {
  services.home-assistant = {
    enable = true;
    # homeassistant_connect_zbt2 is left out on purpose: outside Home Assistant
    # OS it can only offer to flash the stick back to Zigbee.
    extraComponents = [
      "govee_light_local"
      "matter"
      "met"
      "otbr"
      "thread"
    ];
    # Picked by hand instead of default_config, which loads far more than a
    # 1 GB Pi has room for.
    config = {
      homeassistant = {
        name = "Home";
        time_zone = "Europe/Berlin";
        unit_system = "metric";
        external_url = "https://assistant.home.zabka.it";
        # Direct, because the public name makes devices at home look like the
        # router's public address.
        internal_url = "http://home.fritz.box:${toString haPort}";
      };
      frontend = {};
      config = {};
      history = {};
      logbook = {};
      mobile_app = {};
      python_script = {};
      sun = {};
      zeroconf = {};
      # SD-card wear: batch writes and keep little history.
      recorder = {
        commit_interval = 60;
        purge_keep_days = 7;
      };
      # No `initial`: that would undo the user's setting on every restart.
      input_number = {
        living_room_night_level = nightLevel "Living room";
        hallway_night_level = nightLevel "Hallway";
      };
      "automation sun" = [
        {
          id = "lamps_fade_with_the_sun";
          alias = "Lamps fade with the sun";
          triggers = {
            trigger = "state";
            entity_id = "sun.sun";
            attribute = "elevation";
          };
          actions = followSun {sun_before = "{{ trigger.from_state.attributes.elevation }}";};
        }
        {
          id = "lamps_start_at_the_suns_level";
          alias = "Lamps start at the sun's level";
          # Bulbs come online together, all of them after a power cut. The
          # default limit is 10 runs.
          mode = "parallel";
          max = 20;
          triggers = {
            trigger = "state";
            entity_id = lib.attrNames sunLamps;
            from = ["off" "unavailable" "unknown"];
            to = "on";
          };
          actions = followSun {switched_on = "{{ trigger.entity_id }}";};
        }
        {
          id = "lamps_follow_their_night_level";
          alias = "Lamps follow their night level";
          # One move at a time, each waiting for the bulbs to arrive: one still on
          # its way looks like it was set by hand.
          mode = "queued";
          triggers = {
            trigger = "state";
            entity_id = lib.unique (lib.attrValues sunLamps);
            not_from = ["unavailable" "unknown"];
            not_to = ["unavailable" "unknown"];
          };
          actions = [
            (followSun {
              slider_moved = "{{ trigger.entity_id }}";
              slider_before = "{{ trigger.from_state.state | float }}";
            })
            {delay.seconds = 3;}
          ];
        }
      ];
      # Files the web editor writes to.
      automation = "!include automations.yaml";
      scene = "!include scenes.yaml";
      script = "!include scripts.yaml";
    };
  };
  systemd.tmpfiles.rules =
    map (f: "f /var/lib/hass/${f}.yaml 0644 hass hass -")
    ["automations" "scenes" "scripts"]
    ++ ["L+ /var/lib/hass/python_scripts - - - - ${./python_scripts}"];

  systemd.services.rs-matter-server = {
    description = "Matter controller for Home Assistant";
    wantedBy = ["multi-user.target"];
    wants = ["network-online.target"];
    after = ["network-online.target"];
    # It exits if the interface has no IPv6 address yet, which Wi-Fi can still
    # lack once network-online.target is reached.
    startLimitIntervalSec = 0;
    serviceConfig = {
      # It has no authentication, and by default listens on every address. The
      # import is read only until it has a fabric. Leave the flag in: without it
      # an empty state directory gets a new fabric, which the bulbs don't know.
      ExecStart = lib.escapeShellArgs [
        (lib.getExe rsMatterServer)
        "--listen=127.0.0.1:5580"
        "--storage-path=%S/rs-matter-server"
        "--import-matterjs=%S/rs-matter-server/import-matterjs"
        "--mdns-interfaces=${lan}"
        "--disable-bluetooth"
      ];
      Restart = "on-failure";
      RestartSec = 10;

      StateDirectory = "rs-matter-server";
      StateDirectoryMode = "0700";
      DynamicUser = true;
      AmbientCapabilities = [""];
      CapabilityBoundingSet = [""];
      LockPersonality = true;
      NoNewPrivileges = true;
      PrivateTmp = true;
      PrivateUsers = true;
      # No ProcSubset: it reads /proc/net/if_inet6 to keep temporary addresses
      # out of what it advertises.
      ProtectClock = true;
      ProtectControlGroups = true;
      ProtectHome = true;
      ProtectHostname = true;
      ProtectKernelLogs = true;
      ProtectKernelModules = true;
      ProtectKernelTunables = true;
      ProtectProc = "invisible";
      ProtectSystem = "strict";
      RestrictAddressFamilies = ["AF_INET" "AF_INET6" "AF_NETLINK" "AF_UNIX"];
      RestrictNamespaces = true;
      RestrictRealtime = true;
      RestrictSUIDSGID = true;
      SystemCallArchitectures = "native";
      SystemCallFilter = ["@system-service" "~@privileged"];
      UMask = "0077";
    };
  };

  services.openthread-border-router = {
    enable = true;
    backboneInterfaces = [lan];
    interfaceName = thread;
    radio = {
      device = "/dev/zbt2";
      baudRate = 460800;
      flowControl = true;
    };
  };

  # The kernel's cdc_acm drives the stick; this only gives it a stable name.
  services.udev.extraRules = ''
    SUBSYSTEM=="tty", ATTRS{idVendor}=="303a", ATTRS{idProduct}=="831a|4001", ATTRS{product}=="*ZBT-2*", SYMLINK+="zbt2", TAG+="systemd"
  '';

  # Follow the stick, so an unplugged one means a stopped unit rather than a
  # failed deploy and a restart loop.
  systemd.services.otbr-agent = {
    wantedBy = lib.mkForce ["dev-zbt2.device"];
    bindsTo = ["dev-zbt2.device"];
    after = ["dev-zbt2.device"];
  };

  networking.networkmanager.unmanaged = ["interface-name:${thread}"];

  networking.firewall.interfaces = {
    enu1u1u1 = house;
    wlan0 = house;
    tailscale0.allowedTCPPorts = [haPort];
    # Bulbs report state changes on their own schedule, which can outlast the
    # connection-tracking entry that would otherwise let the packets in.
    ${thread}.allowedUDPPortRanges = [
      {
        from = 1024;
        to = 65535;
      }
    ];
  };

  zramSwap.enable = true;
}
