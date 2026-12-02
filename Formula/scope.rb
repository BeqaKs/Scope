# Homebrew formula for Scope (CLI: `scope`). Dist package name on PyPI will be
# `scope-guard`; the command remains `scope`.
#
# Intended for tap: BeqaKs/homebrew-scope
#   brew install beqaks/scope/scope
#
# After Beqa cuts a GitHub release tag, refresh url/sha256:
#   bash scripts/homebrew_update_formula.sh v0.4.0
#
# Once `scope-guard` is on PyPI, prefer a poet-generated resource formula;
# until then this builds from the GitHub source tarball.

class Scope < Formula
  include Language::Python::Virtualenv

  desc "Local security companion for AI coding agents"
  homepage "https://github.com/BeqaKs/Scope"
  url "https://github.com/BeqaKs/Scope/archive/refs/tags/v0.4.0.tar.gz"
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
    assert_match "0.", shell_output("#{bin}/scope version")
  end
end
