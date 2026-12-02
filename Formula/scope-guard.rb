# Homebrew formula for Scope Guard (CLI: `scope`).
# Dist / product name: scope-guard. Command remains `scope`.
#
# Tap: BeqaKs/homebrew-tap (private until launch; public at launch)
#   brew install beqaks/tap/scope-guard
#
# After Beqa cuts a GitHub tag, refresh url/sha256 in this repo (do not push
# the tap from agents):
#   bash scripts/homebrew_update_formula.sh v1.0.0rc1
#
# Once `scope-guard` is on PyPI, prefer a poet-generated resource formula;
# until then this builds from the GitHub source tarball.

class ScopeGuard < Formula
  include Language::Python::Virtualenv

  desc "Scope Guard — local security companion for AI coding agents"
  homepage "https://github.com/BeqaKs/Scope"
  url "https://github.com/BeqaKs/Scope/archive/refs/tags/v1.0.0rc1.tar.gz"
  sha256 "REPLACE_WITH_RELEASE_TARBALL_SHA256"
  license "Apache-2.0"
  head "https://github.com/BeqaKs/Scope.git", branch: "main"

  depends_on "python@3.12"

  def install
    virtualenv_create(libexec, "python3.12")
    system libexec/"bin/pip", "install", buildpath.to_s
    bin.install_symlink libexec/"bin/scope"
  end

  test do
    assert_match(/\d+\./, shell_output("#{bin}/scope version"))
  end
end
