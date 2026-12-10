{
  lib,
  fetchzip,
  python3Packages,
}:

let
  inherit (lib.importTOML ../pyproject.toml) project;

  # The fork at github.com/hearot/unicodeit, at the commit set in pyproject.toml.
  unicodeit = python3Packages.buildPythonPackage {
    pname = "unicodeit";
    version = "0.10.0";
    pyproject = true;

    src = fetchzip {
      url = lib.removePrefix "unicodeit @ " (
        lib.findFirst (lib.hasPrefix "unicodeit @ ") (throw "unicodeit is not a dependency")
          project.dependencies
      );
      hash = "sha256-voJ2xocs8SXWwRkHlag/rnfkQRBxJNYb3v9iqa7ahHY=";
    };

    build-system = [ python3Packages.hatchling ];
    nativeCheckInputs = [ python3Packages.pytestCheckHook ];

    meta = {
      description = "Converts LaTeX tags to Unicode";
      homepage = "https://github.com/hearot/unicodeit";
      license = lib.licenses.mit;
    };
  };
in
python3Packages.buildPythonApplication {
  pname = project.name;
  inherit (project) version;
  pyproject = true;

  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ../LICENSE
      ../README.md
      ../bot.py
      ../pyproject.toml
      ../tests/test_bot.py
    ];
  };

  build-system = [ python3Packages.setuptools ];

  dependencies = [
    python3Packages.python-telegram-bot
    unicodeit
  ];

  nativeCheckInputs = [ python3Packages.pytestCheckHook ];

  meta = {
    inherit (project) description;
    homepage = project.urls.Repository;
    license = lib.licenses.mit;
    mainProgram = "unicodeitbot";
  };
}
