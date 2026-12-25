using MediaBrowser.Common.Plugins;

namespace Jellyfin.Plugin.MediaAuthorization;

/// <summary>Require a current Jellyfin user on formerly anonymous media actions.</summary>
public sealed class Plugin : BasePlugin
{
    public override string Name => "Media Authorization";

    public override Guid Id => new("6977acd5-9d33-4cd7-8158-b6aa426dba84");

    public override string Description => "Require a current user on Jellyfin 12.4's formerly anonymous media actions.";
}
