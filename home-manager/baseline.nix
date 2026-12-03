{
  pkgs,
  config,
  lib,
  ...
}: let
  cfg = config.my.user;
  hasIdentity = cfg.name != null && cfg.email != null;
in {
  options.my.nixGL.enable = lib.mkEnableOption "nixGL wrappers for GPU-accelerated apps (needed on non-NixOS)";

  options.my.user = {
    name = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Full name used for version control identity (e.g. jj, git).";
    };
    email = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Email address used for version control identity (e.g. jj, git).";
    };
    sshKeyName = lib.mkOption {
      type = lib.types.str;
      default = "github_key";
      description = "Name of the default SSH key file in ~/.ssh/ (without extension).";
    };
  };

  config = {
    home.packages = [
      pkgs.alejandra
      pkgs.asdf-vm
      pkgs.difftastic
      pkgs.gh
      pkgs.git-cinnabar
      pkgs.mergiraf
      pkgs.pre-commit
      pkgs.ripgrep
      pkgs.shellcheck
      (pkgs.writeShellScriptBin "jj-precommit" ''
        exec ${pkgs.python3}/bin/python3 ${../scripts/jj-precommit.py} "$@"
      '')
      (pkgs.writeShellScriptBin "jj-check-ac" (builtins.readFile ../scripts/jj-check-ac.sh))
      (pkgs.writeShellScriptBin "jj-check-wip" (builtins.readFile ../scripts/jj-check-wip.sh))
      (pkgs.writeShellScriptBin "jj-push-revset" (builtins.readFile ../scripts/jj-push-revset.sh))
    ];

    # Global asdf defaults. Each plugin listed here resolves to `system`
    # so the shim falls through to whatever's on PATH (Nix-provided, usually).
    # Projects that need a pinned toolchain place their own .tool-versions
    # in the repo root, which wins over this file.
    home.file.".tool-versions".text = ''
      java system
      maven system
      python system
      terraform system
      terraform-docs system
    '';

    programs.bash = {
      enable = true;
      initExtra = ''
        [[ -f "$HOME/.cargo/env" ]] && source "$HOME/.cargo/env"

        # asdf-vm shim path (Go-based asdf needs no shell hook, only PATH).
        export PATH="''${ASDF_DATA_DIR:-$HOME/.asdf}/shims:$PATH"
      '';
    };

    programs.neovim = {
      enable = true;
      defaultEditor = true;
      viAlias = true;
      vimAlias = true;
      withPython3 = false;
      withRuby = false;
      initLua = builtins.readFile ./nvim.lua;
    };

    programs.zsh = {
      enable = true;
      # Cap how much heap any single process started from zsh may claim.
      #
      # The motivating case is zsh's own filename generation: a multi-component
      # pattern such as /nix/store/*/lib walks all ~176k store entries and
      # allocates from zsh's arena without ever releasing, which has grown past
      # 25 GiB. That is enough to trip systemd-oomd, and because the whole
      # multiplexer session lives in one cgroup, oomd kills every pane at once.
      # zsh offers no global cap on match count -- the Yn glob qualifier is
      # per-pattern -- so bound the memory instead of the matches.
      #
      # -d (RLIMIT_DATA) rather than -v (RLIMIT_AS): it bounds heap that is
      # actually written, while still permitting the large PROT_NONE address
      # space reservations that language runtimes make at startup.
      #
      # This belongs in .zshenv, not .zshrc: a non-interactive `zsh -c` reads
      # only the former, and that is exactly how tooling runs commands -- the
      # shape that blew up in the first place.
      #
      # Only the soft limit is set, so a deliberately heavy job can lift it for
      # itself with `ulimit -Sd unlimited`, or by exporting ZSH_HEAP_LIMIT_KB.
      envExtra = ''
        () {
          local limit=''${ZSH_HEAP_LIMIT_KB:-12582912}
          [[ $limit == none ]] && return
          ulimit -Sd "$limit" 2>/dev/null
        }
      '';
      initContent = ''
        [[ -f "$HOME/.cargo/env" ]] && source "$HOME/.cargo/env"

        # asdf-vm shim path (Go-based asdf needs no shell hook, only PATH).
        export PATH="''${ASDF_DATA_DIR:-$HOME/.asdf}/shims:$PATH"

        if ! command -v code >/dev/null 2>&1 && command -v code-insiders >/dev/null 2>&1; then
          alias code='code-insiders'
        fi

        # Forward completions for the `jj push` alias to `jj git push`.
        # Clap's dynamic completer doesn't see user-defined jj aliases, so
        # rewrite the words array before delegating.
        _jj_alias_complete() {
          if [[ ''${words[2]:-} == push ]]; then
            words=("''${words[1]}" git "''${words[@]:1}")
            (( CURRENT++ ))
          fi
          _clap_dynamic_completer_jj
        }
        if (( ! $+functions[_clap_dynamic_completer_jj] )); then
          autoload -Uz _jj 2>/dev/null && _jj 2>/dev/null
        fi
        (( $+functions[_clap_dynamic_completer_jj] )) && compdef _jj_alias_complete jj
      '';
      # Neither of these is an oh-my-zsh builtin; they are standalone plugin
      # repos packaged in nixpkgs, so they load through programs.zsh.plugins.
      plugins = [
        {
          # chisui/zsh-nix-shell: wraps nix-shell so the spawned shell is zsh
          # rather than bash. `--pure` still gets bash, by upstream design.
          name = "zsh-nix-shell";
          src = pkgs.zsh-nix-shell;
          file = "share/zsh-nix-shell/nix-shell.plugin.zsh";
        }
        {
          # spwhitt/nix-zsh-completions: completions for the nix-* and nixos-*
          # commands. share/zsh/site-functions lands on fpath before oh-my-zsh
          # runs compinit (plugin fpath is order 560, oh-my-zsh is 800).
          name = "nix-zsh-completions";
          src = pkgs.nix-zsh-completions;
          file = "share/zsh/plugins/nix/nix-zsh-completions.plugin.zsh";
        }
      ];
      shellAliases = {
        tmux = "tmux -u";
        tf = "terraform";
        dck = "docker compose";
      };
      sessionVariables = {
        RUST_BACKTRACE = "1";
        JAVA_HOME = "/etc/alternatives/java_sdk";
      };
      oh-my-zsh = {
        enable = true;
        plugins = [
          "tmux"
          "git"
          "python"
          "rust"
        ];
        extraConfig = ''
          COMPLETION_WAITING_DOTS="true"
          HIST_STAMPS="yyyy-mm-dd"
        '';
      };
    };
    home.shell.enableZshIntegration = true;

    programs.direnv = {
      enable = true;
      nix-direnv.enable = true;
    };
    programs.delta = {
      enable = true;
      enableGitIntegration = true;
      enableJujutsuIntegration = true;
      options = {
        navigate = true;
        side-by-side = true;
      };
    };

    # TODO: reintroduce nbdime: nixpkgs only has python3Packages.nbdime (no pkgs.nbdime) and
    # home-manager has no module, so the diff/merge drivers and attributes need wiring by hand.
    programs.git = {
      package = pkgs.gitFull;
      enable = true;
      lfs.enable = true;
      settings.user.name = lib.mkIf hasIdentity cfg.name;
      settings.user.email = lib.mkIf hasIdentity cfg.email;
      signing = {
        signByDefault = true;
        format = "ssh";
        key = "/home/${config.home.username}/.ssh/${cfg.sshKeyName}.pub";
      };
      settings = {
        core = {
          editor = lib.getExe config.programs.neovim.finalPackage;
        };
        alias = {
          root = "rev-parse --show-toplevel";
          difft = "-c diff.external=difft diff";
        };
        rerere.enable = true;
        fetch.prune = true;
        checkout.defaultRemote = "origin";

        sendemail = {
          smtpserver = "smtp.migadu.com";
          smtpuser = "git@zabka.it";
          smtpencryption = "ssl";
          smptserverport = 465;
        };
        init.defaultBranch = "main";
        pull.ff = "only";
        merge.conflictstyle = "diff3";
        diff.colorMoved = "default";
        push = {
          default = "upstream";
          autoSetupRemote = true;
        };
      };
    };

    programs.starship = {
      enable = true;
      settings = {
        custom.jj = {
          description = "The current jj status";
          when = "jj --ignore-working-copy root";
          symbol = "🥋 ";
          command = ''
            jj log --revisions @ --no-graph --ignore-working-copy --color always --limit 1 --template '
            separate(" ",
                change_id.shortest(4),
                bookmarks,
                "|",
                concat(
                if(conflict, "💥"),
                if(divergent, "🚧"),
                if(hidden, "👻"),
                if(immutable, "🔒"),
                ),
                raw_escape_sequence("\x1b[1;32m") ++ if(empty, "(empty)"),
                raw_escape_sequence("\x1b[1;32m") ++ coalesce(
                truncate_end(29, description.first_line(), "…"),
                "(no description set)",
                ) ++ raw_escape_sequence("\x1b[0m"),
            )
            '
          '';
        };
        git_status.disabled = true;
        git_commit.disabled = true;
        git_metrics.disabled = true;
        git_branch.disabled = true;
      };
    };
    programs.zellij.enable = true;

    services.ssh-agent.enable = true;

    programs.ssh = {
      enable = true;
      enableDefaultConfig = false;
      extraOptionOverrides = {
        IgnoreUnknown = "GSSAPIKexAlgorithms,GSSAPIAuthentication";
        IdentityFile = "~/.ssh/${cfg.sshKeyName}";
        AddKeysToAgent = "yes";
      };
      settings = {
        "jannis-gogs" = {
          HostName = "omniskop.de";
          User = "gogs";
        };
        "hg.mozilla.org" = {
          User = "szabka@mozilla.com";
          IdentityFile = "~/.ssh/mozilla";
        };
        "b8" = {
          HostName = "100.127.109.161";
          User = "homeserver";
        };
        "tischtennis" = {
          HostName = "tischtennis.einetollewebsite.de";
          IdentityFile = "~/.ssh/${cfg.sshKeyName}";
          User = "ubuntu";
        };
        "sect" = {
          HostName = "192.168.140.52";
          IdentityFile = "~/.ssh/${cfg.sshKeyName}";
          User = "root";
        };
        "tompute" = {
          HostName = "tompute.sect.tu-berlin.de";
          User = "vringar";
        };
        "dmh" = {
          HostName = "dmh-neu.tailbaace.ts.net";
          User = "kleing";
        };
      };
    };

    # Fedora's SSH rejects the home-manager-managed store symlink, so
    # fixSSHConfigPermissions below replaces it with a mode-600 copy. That copy is
    # a regular file home-manager does not own, so the next activation that wants to
    # re-create the link aborts with "would be clobbered" (backupFileExtension is
    # unset repo-wide). Deletion is left manual on purpose — this only reports what
    # the pending deletion would discard.
    home.activation.diffSSHConfig = lib.hm.dag.entryBefore ["checkLinkTargets"] ''
      sshConfig="${config.home.homeDirectory}/.ssh/config"
      newSSHConfig="$newGenPath/home-files/.ssh/config"
      if [ -e "$sshConfig" ] && [ ! -L "$sshConfig" ] && [ -e "$newSSHConfig" ]; then
        if ! ${pkgs.diffutils}/bin/diff -q "$sshConfig" "$newSSHConfig" >/dev/null; then
          echo "ssh config on disk differs from the pending generation:"
          ${pkgs.diffutils}/bin/diff -u --label "on disk: $sshConfig" \
            --label "new generation" "$sshConfig" "$newSSHConfig" || true
          echo "Activation will fail on this file. Delete it to accept the new version:"
          echo "  rm $sshConfig"
        fi
      fi
    '';

    # SSH config in Nix store is world-readable (444), but Fedora's SSH requires 600.
    # This activation script replaces the symlink with a copy that has proper permissions.
    home.activation.fixSSHConfigPermissions = lib.hm.dag.entryAfter ["linkGeneration"] ''
      sshConfig="${config.home.homeDirectory}/.ssh/config"
      if [ -L "$sshConfig" ]; then
        realSource=$(readlink -f "$sshConfig")
        rm "$sshConfig"
        cp "$realSource" "$sshConfig"
        chmod 600 "$sshConfig"
      fi
    '';

    programs.jujutsu = {
      enable = true;
      settings =
        {
          merge-tools.difft = {
            program = lib.getExe pkgs.difftastic;
            diff-args = ["--color=always" "$left" "$right"];
          };
          aliases = {
            difft = ["diff" "--tool" "difft"];
            push = [
              "util"
              "exec"
              "--"
              "bash"
              "-c"
              ''
                set -euo pipefail
                if [[ ! -f .pre-commit-config.yaml ]]; then
                  exec jj git push "$@"
                fi
                commits=$(jj log -r 'trunk()..@' --no-graph -T 'change_id ++ "\n"' 2>/dev/null || true)
                if [[ -z "$commits" ]]; then
                  echo "No commits to push"
                  exit 0
                fi
                PUSH_REVSET=$(jj-push-revset "$@")
                echo "Running pre-commit checks on push revset: $PUSH_REVSET"
                jj-precommit --revset "$PUSH_REVSET"
                jj-check-ac --revset "$PUSH_REVSET"
                jj-check-wip "$PUSH_REVSET"
                echo "All checks passed, pushing..."
                exec jj git push "$@"
              ''
              ""
            ];
          };
        }
        // lib.optionalAttrs hasIdentity {
          user = {
            name = cfg.name;
            email = cfg.email;
          };
        };
    };
    # The state version is required and should stay at the version you
    # originally installed.
    home.stateVersion = "25.11";
  };
}
