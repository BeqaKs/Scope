# Legacy stub — canonical packaging lives in packaging/homebrew/.
# Copy packaging/homebrew/Formula/scope-guard.rb + Casks/scope-bar.rb into
# BeqaKs/homebrew-tap when publishing (Beqa only; agents do not push the tap).
#
# Single-command UX:
#   brew install --cask beqaks/tap/scope-bar
#
# After Beqa cuts a GitHub tag, refresh url/sha256:
#   bash scripts/homebrew_update_formula.sh brew-v1.0.0rc3 packaging/homebrew/Formula/scope-guard.rb

class ScopeGuard < Formula
  include Language::Python::Virtualenv

  desc "Scope Guard — local security companion for AI coding agents"
  homepage "https://github.com/BeqaKs/Scope"
  url "https://github.com/BeqaKs/Scope/archive/refs/tags/brew-v1.0.0rc3.tar.gz"
  sha256 "REPLACE_WITH_RELEASE_TARBALL_SHA256"
  license "Apache-2.0"
  head "https://github.com/BeqaKs/Scope.git", branch: "main"

  depends_on "python@3.13"

  def install
    # Prefer packaging/homebrew/Formula/scope-guard.rb (full resource blocks).
    virtualenv_create(libexec, "python3.13")
    system libexec/"bin/pip", "install", "#{buildpath}[watch]"
    bin.install_symlink libexec/"bin/scope"
  end

  def caveats
    <<~EOS
      Canonical formula+cask: packaging/homebrew/ (see docs/design/DISTRIBUTION.md).
      CLI: brew install beqaks/tap/scope-guard
      One-step install once the tap is public:
        brew install --cask beqaks/tap/scope-bar
    EOS
  end

  test do
    assert_match(/\d+\./, shell_output("#{bin}/scope version"))
  end
end
