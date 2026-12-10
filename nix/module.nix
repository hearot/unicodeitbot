self:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.unicodeitbot;
in
{
  options.services.unicodeitbot = {
    enable = lib.mkEnableOption "unicodeitbot, a Telegram bot that converts LaTeX to Unicode";

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
      defaultText = lib.literalMD "the `default` package of this flake";
      description = "The unicodeitbot package to use.";
    };

    tokenFile = lib.mkOption {
      type = lib.types.externalPath;
      example = "/run/secrets/unicodeitbot-token";
      description = ''
        File containing the Telegram bot token. It is read by systemd, so that
        it may be readable by root only, and must not be in the Nix store.
      '';
    };

    modes = lib.mkOption {
      type = lib.types.enum [
        "both"
        "full"
        "pure"
      ];
      default = "both";
      description = ''
        Whether texts can be converted with shortcuts like `\RR` (`full`), without
        them (`pure`), or both ways. A way that is not enabled has no command and no inline result.
      '';
    };

    defaultMode = lib.mkOption {
      type = lib.types.enum [
        "full"
        "pure"
      ];
      default = "full";
      description = ''
        How messages without a command are converted, if both ways are enabled.
        It is also the first of the inline results.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.services.unicodeitbot = {
      description = "Telegram bot that converts LaTeX to Unicode";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];

      environment = {
        BOT_TOKEN_FILE = "%d/token";
        BOT_MODES = cfg.modes;
        BOT_DEFAULT_MODE = cfg.defaultMode;
      };

      serviceConfig = {
        ExecStart = lib.getExe cfg.package;
        LoadCredential = "token:${cfg.tokenFile}";
        Restart = "on-failure";
        RestartSec = 10;

        DynamicUser = true;
        CapabilityBoundingSet = "";
        LockPersonality = true;
        MemoryDenyWriteExecute = true;
        NoNewPrivileges = true;
        PrivateDevices = true;
        PrivateUsers = true;
        ProcSubset = "pid";
        ProtectClock = true;
        ProtectControlGroups = true;
        ProtectHome = true;
        ProtectHostname = true;
        ProtectKernelLogs = true;
        ProtectKernelModules = true;
        ProtectKernelTunables = true;
        ProtectProc = "invisible";
        ProtectSystem = "strict";
        RestrictAddressFamilies = [
          "AF_INET"
          "AF_INET6"
          "AF_UNIX"
        ];
        RestrictNamespaces = true;
        RestrictRealtime = true;
        SystemCallArchitectures = "native";
        SystemCallFilter = [
          "@system-service"
          "~@privileged"
        ];
        UMask = "0077";
      };
    };
  };
}
