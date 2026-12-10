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
  };

  config = lib.mkIf cfg.enable {
    systemd.services.unicodeitbot = {
      description = "Telegram bot that converts LaTeX to Unicode";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];

      environment.BOT_TOKEN_FILE = "%d/token";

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
