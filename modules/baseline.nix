{pkgs, ...}: let
  sources = import ../npins;
in {
  # Enable networking
  networking.networkmanager.enable = true;

  # Set your time zone.
  time.timeZone = "Europe/Berlin";

  # Select internationalisation properties.
  i18n.defaultLocale = "en_GB.UTF-8";
  i18n.extraLocaleSettings = {
    LC_ADDRESS = "de_DE.UTF-8";
    LC_IDENTIFICATION = "de_DE.UTF-8";
    LC_MEASUREMENT = "de_DE.UTF-8";
    LC_MONETARY = "de_DE.UTF-8";
    LC_NAME = "de_DE.UTF-8";
    LC_NUMERIC = "de_DE.UTF-8";
    LC_PAPER = "de_DE.UTF-8";
    LC_TELEPHONE = "de_DE.UTF-8";
    LC_TIME = "sv_SE.UTF-8"; # Swedish dates
  };

  # Nix settings
  nix.settings = {
    experimental-features = ["nix-command" "flakes"];
    # Hardlink identical store files at build time, rather than in a periodic
    # full-store sweep under the global lock.
    auto-optimise-store = true;
  };

  # Reap old generations. Note that boot.loader.*.configurationLimit only trims
  # the boot menu, not the profile generations that keep their closures alive.
  nix.gc = {
    automatic = true;
    dates = "weekly";
    options = "--delete-older-than 30d";
  };
  # An overdue collection starts during boot. Let home-manager activate first:
  # it calls nix-build, holds up the login screen and gives up after 5 minutes.
  systemd.services.nix-gc.after = ["home-manager-vringar.service"];

  # Clear /tmp on every boot
  boot.tmp.cleanOnBoot = true;

  # SSH server
  services.openssh = {
    enable = true;
    settings = {
      PasswordAuthentication = false;
      KbdInteractiveAuthentication = false;
    };
  };

  # Mosh: roaming-tolerant shell over UDP 60000-61000 (firewall opened by module)
  programs.mosh.enable = true;

  # Disable systemd-ssh-proxy Include in /etc/ssh/ssh_config — the included
  # file lives in the nix store (owned by nobody:nogroup) and SSH refuses to
  # read config files not owned by root or the current user.
  programs.ssh.systemd-ssh-proxy.enable = false;

  # Allow passwordless sudo for colmena remote deployment
  # See: https://github.com/zhaofengli/colmena/blob/main/src/nix/host/ssh.rs
  security.sudo.extraRules = [
    {
      users = ["vringar"];
      commands = [
        {
          command = "/run/current-system/sw/bin/nix-env --profile /nix/var/nix/profiles/system --set /nix/store/*";
          options = ["NOPASSWD"];
        }
        {
          command = "/nix/store/*/bin/switch-to-configuration *";
          options = ["NOPASSWD"];
        }
      ];
    }
  ];

  services.tailscale.enable = true;

  # System packages
  environment.systemPackages = with pkgs; [
    vim
    wget
    curl
    npins
    (pkgs.callPackage "${sources.agenix}/pkgs/agenix.nix" {})
    lixPackageSets.git.colmena
    git
    git-lfs
    cifs-utils
    jujutsu
    pkgs.home-manager
    python3
    python3Packages.python-lsp-server
  ];

  home-manager = {
    useGlobalPkgs = true;
    users.vringar = import ../home-manager/baseline.nix;
  };
  programs.zsh.ohMyZsh.enable = true;
  programs.zsh.enable = true;

  # User configuration
  users.users.vringar =
    import ../user {pkgs = pkgs;}
    // {
      linger = true;
      openssh.authorizedKeys.keyFiles = import ../home-manager/files/ssh/login-keys.nix;
    };
}
