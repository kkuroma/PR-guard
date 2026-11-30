{
  description = "PR-guard";
  inputs.nixpkgs.url = "github:nixos/nixpkgs/5adc50831c259f87faeb09ddf930d43597197473";
  inputs.semgrep-rules = {
    url = "github:semgrep/semgrep-rules/a5ad1714f00c";
    flake = false;
  };
  outputs = { self, nixpkgs, semgrep-rules }:
  let
    pkgs = import nixpkgs { system = "x86_64-linux"; config.allowUnfree = true; };
    lib = nixpkgs.lib;
  in {
    devShells.x86_64-linux.default = pkgs.mkShell {
      packages = with pkgs; [
        python3
        uv
        ruff
        black
        pyright
        git
        opencode
        forgejo-lts
      ];
      DEV_SHELL = "PR-guard";
      UV_PYTHON = "${pkgs.python3}/bin/python3";
      UV_PYTHON_DOWNLOADS = "never";
      SSL_CERT_FILE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
      SEMGREP_RULES = "${semgrep-rules}";
      SEMGREP_SEND_METRICS = "off";
      LD_LIBRARY_PATH = lib.makeLibraryPath (with pkgs; [ stdenv.cc.cc.lib zlib ]);
      shellHook = ''
        # The host bundle also trusts private CAs, such as the one serving the model endpoint
        if [ -f /etc/ssl/certs/ca-certificates.crt ]; then
          export SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
        fi
        if [ -d .venv ]; then
          export VIRTUAL_ENV="$PWD/.venv"
          export PATH="$PWD/.venv/bin:$PATH"
        fi
        [[ $- == *i* ]] && exec zsh
      '';
    };
  };
}
