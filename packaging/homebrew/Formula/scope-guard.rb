# Formula: scope-guard (CLI: `scope`)
# Product / dist name: Scope Guard. Ships with [watch] (Textual) via resource blocks.
#
# Homebrew does NOT support formula → cask `depends_on`. Single-command UX is the
# companion cask: `brew install --cask beqaks/tap/scope-bar` (depends_on this formula).
# CLI-only: `brew install beqaks/tap/scope-guard`.
#
# D052: no Rust/LLVM — Scope dropped pydantic/pyyaml; all resources are pure-Python
# sdists (no compiler toolchain, no libyaml).
#
# Refresh resources after dependency bumps (Beqa's Mac / CI with network):
#   uv pip compile --extra watch -o /tmp/req.txt pyproject.toml
#   then re-resolve sdists on PyPI (see packaging/homebrew/README.md).
#
# Before publishing the tap, replace url/sha256 with the GitHub tag tarball
# (or PyPI sdist). sha256 stays all-zeros until the tag exists:
#   bash scripts/homebrew_update_formula.sh brew-v1.0.0rc7 packaging/homebrew/Formula/scope-guard.rb
# Or: bash scripts/release.sh --prepare (updates cask; formula sha after tag).
# Agents do not push BeqaKs/homebrew-tap.

class ScopeGuard < Formula
  include Language::Python::Virtualenv

  desc "Local security companion for AI coding agents"
  homepage "https://github.com/BeqaKs/Scope"
  # Private release sdist via GitHub API asset URL (browser download URLs 404 on
  # private repos). Token is optional at load time so uninstall/info/list work;
  # download still needs HOMEBREW_GITHUB_API_TOKEN (repo scope).
  github_api_token = ENV.fetch("HOMEBREW_GITHUB_API_TOKEN", nil)
  download_headers = ["Accept: application/octet-stream"]
  download_headers << "Authorization: Bearer #{github_api_token}" if github_api_token
  url "https://api.github.com/repos/BeqaKs/Scope/releases/assets/878466924",
      headers: download_headers
  version "1.0.0rc7"
  sha256 "be1e054195946e2af8c26fa022888a5de3847a7af678e554dc48b01c80b58ce5"
  license "Apache-2.0"
  head "https://github.com/BeqaKs/Scope.git", branch: "main"

  depends_on "python@3.13"

  # Runtime deps for scope-guard[watch] (locked 2026-12-02 via uv pip compile;
  # pydantic/pyyaml removed 2026-12-02 — D052 lean install).
  # Typer pinned to 0.28.0 (D064): 0.29+ requires pydantic and breaks brew install.
  resource "annotated-doc" do
    url "https://files.pythonhosted.org/packages/0b/7d/bdbf3062e5dae31da8b3de1e3269110beb93d268df4a7f6d22b167c6cee0/annotated_doc-0.0.7.tar.gz"
    sha256 "0a30ef8f5322a4173720ae6712dc9a5e58f5a19868f3f167b4b5778db066c2b5"
  end

  resource "linkify-it-py" do
    url "https://files.pythonhosted.org/packages/45/98/7a1a5f31fd5c7ba93e963b168e244b8e3dd705b3d2a718e3c3307583bf57/linkify_it_py-2.2.0.tar.gz"
    sha256 "907acd2d17ac1fbb9ddb62c8957ccbd6158cac602231a15c3b0cd1e215f03cee"
  end

  resource "markdown-it-py" do
    url "https://files.pythonhosted.org/packages/16/fc/cee2c45553c9a9bf77d8b0c391560c556d7ed756b1f0bb35eb5d48db09ea/markdown_it_py-4.3.0.tar.gz"
    sha256 "91a58fa5b72c71a40cf7177250fd767480d7a2bb3ac426ccfb76fb90305fdaaa"
  end

  resource "mdit-py-plugins" do
    url "https://files.pythonhosted.org/packages/ad/a4/77a4e1be19fd9b08993c76d5e54979ac836b327754f1f5fecfed1b56cc67/mdit_py_plugins-0.7.0.tar.gz"
    sha256 "26d2179227aaf4d1dc7acffe7a738cbd15cade6b5a61cff0a2cbf9fed93efede"
  end

  resource "mdurl" do
    url "https://files.pythonhosted.org/packages/d6/54/cfe61301667036ec958cb99bd3efefba235e65cdeb9c84d24a8293ba1d90/mdurl-0.1.2.tar.gz"
    sha256 "bb413d29f5eea38f31dd4754dd7377d4465116fb207585f97bf925588687c1ba"
  end

  resource "platformdirs" do
    url "https://files.pythonhosted.org/packages/d6/96/549558270586699a271a18b1111482dc3fc39baa0ef61d183e230d2c961d/platformdirs-4.14.9.tar.gz"
    sha256 "c6b188e03ffd4dfe1bf8c4bcb47cd94711af244a9852dbff60297bd753684d5d"
  end

  resource "pygments" do
    url "https://files.pythonhosted.org/packages/49/2e/ced460408999b33da6b31b0021b0f37d329e202d4169aeb164493778f25b/pygments-2.21.0.tar.gz"
    sha256 "610ca751c9bc2492b38eb9a38a7fbc93edbbb2d7182edaf34e66ae493dee5c8c"
  end

  resource "rich" do
    url "https://files.pythonhosted.org/packages/c0/8f/0722ca900cc807c13a6a0c696dacf35430f72e0ec571c4275d2371fca3e9/rich-15.0.0.tar.gz"
    sha256 "edd07a4824c6b40189fb7ac9bc4c52536e9780fbbfbddf6f1e2502c31b068c36"
  end

  resource "shellingham" do
    url "https://files.pythonhosted.org/packages/58/15/8b3609fd3830ef7b27b655beb4b4e9c62313a4e8da8c676e142cc210d58e/shellingham-1.5.4.tar.gz"
    sha256 "8dbca0739d487e5bd35ab3ca4b36e11c4078f3a234bfce294b0a0291363404de"
  end

  resource "textual" do
    url "https://files.pythonhosted.org/packages/00/21/39a76b01bd5eea82a04baaca7580e105d8c59450df03998345bb2cfb307b/textual-8.2.8.tar.gz"
    sha256 "3f106a9fbc73e39dd266c9712432087de78a6d644084c7c241d6a25c3169115b"
  end

  resource "typer" do
    url "https://files.pythonhosted.org/packages/ad/8f/21021859316f44289101638dc74d82e13d722d8533e4b8708a3ab7c8461a/typer-0.28.0.tar.gz"
    sha256 "69ab84ef79fd601cff071bbd2566d855ecadfd93adbc4b3360b9924359bdd857"
  end

  resource "typing-extensions" do
    url "https://files.pythonhosted.org/packages/f6/cc/6253133b5bb138fc3306cebfbda2c520f545d36b5be2c7255cc528bb45d6/typing_extensions-4.16.0.tar.gz"
    sha256 "dc983d19a509c94dba722ee6abd33940f7c05a89e243c47e907eb4db6f1a43e5"
  end

  # uc-micro-py is required by linkify-it-py.
  resource "uc-micro-py" do
    url "https://files.pythonhosted.org/packages/91/7a/146a99696aee0609e3712f2b44c6274566bc368dfe8375191278045186b8/uc-micro-py-1.0.3.tar.gz"
    sha256 "d321b92cff673ec58027c04015fcaa8bb1e005478643ff4a500882eaab88c48a"
  end

  def install
    virtualenv_install_with_resources
  end

  def caveats
    tap_token = tap ? tap.name : "beqaks/tap"
    <<~EOS
      Scope Guard CLI is installed as `scope` (watch/Textual included).

      For the macOS menu bar app in one step, prefer:
        brew install --cask #{tap_token}/scope-bar
      (that cask depends on this formula).

      First run:
        scope init
    EOS
  end

  test do
    assert_match(/\d+\./, shell_output("#{bin}/scope version"))
  end
end
