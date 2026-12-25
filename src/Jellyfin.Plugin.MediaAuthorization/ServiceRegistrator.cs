using Jellyfin.Api.Auth.DefaultAuthorizationPolicy;
using Jellyfin.Api.Constants;
using Jellyfin.Api.Extensions;
using MediaBrowser.Controller;
using MediaBrowser.Controller.Plugins;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;

namespace Jellyfin.Plugin.MediaAuthorization;

/// <summary>Use the server's own authentication scheme, user policy and DI.</summary>
public sealed class ServiceRegistrator : IPluginServiceRegistrator
{
    internal const string PolicyName = "Jellyfin.Plugin.MediaAuthorization.CurrentUser";

    public void RegisterServices(IServiceCollection services, IServerApplicationHost applicationHost)
    {
        services.AddAuthorization(options => options.AddPolicy(PolicyName, policy => policy
            .AddAuthenticationSchemes(AuthenticationSchemes.CustomAuthentication)
            .RequireAuthenticatedUser()
            .AddRequirements(new DefaultAuthorizationRequirement())
            .RequireAssertion(context =>
                !context.User.GetIsApiKey() && context.User.GetUserId() != Guid.Empty)));

        services.AddOptions<MvcOptions>()
            .PostConfigure<ILogger<MediaConvention>>((options, logger) =>
                options.Conventions.Add(new MediaConvention(logger, applicationHost.ApplicationVersion)));
    }
}
