using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc.ActionConstraints;
using Microsoft.AspNetCore.Mvc.ApplicationModels;
using Microsoft.Extensions.Logging;

namespace Jellyfin.Plugin.MediaAuthorization;

/// <summary>Set native authorization metadata only on the pinned unsecured media actions.</summary>
internal sealed class MediaConvention(ILogger<MediaConvention> logger, Version serverVersion) : IApplicationModelConvention
{
    public void Apply(ApplicationModel model)
    {
        VerifyServerVersion();
        var targets = FindTargets(model);
        foreach (var action in targets)
        {
            foreach (var selector in action.Selectors)
                selector.EndpointMetadata.Add(new AuthorizeAttribute(ServiceRegistrator.PolicyName));
        }

        logger.LogInformation("Media Authorization bound {Actions} actions and {Selectors} method-route selectors",
            targets.Count, MediaInventory.Actions.Values.Sum(routes => routes.Length));
    }

    private void VerifyServerVersion()
    {
        if (serverVersion != MediaInventory.ServerVersion)
            throw new InvalidOperationException("Media Authorization supports only Jellyfin 12.4.0.0. Re-audit on upgrade.");
    }

    private static List<ActionModel> FindTargets(ApplicationModel model)
    {
        var found = new HashSet<(Type, string)>();
        var targets = new List<ActionModel>();
        foreach (var controller in model.Controllers)
        {
            foreach (var action in controller.Actions)
            {
                var key = (controller.ControllerType.AsType(), action.ActionMethod.Name);
                if (!MediaInventory.Actions.TryGetValue(key, out var expected))
                    continue;

                if (!found.Add(key))
                    throw new InvalidOperationException("Duplicate protected media action.");

                VerifyUnsecured(controller, action);
                VerifySelectors(action, expected);
                targets.Add(action);
            }
        }

        if (!found.SetEquals(MediaInventory.Actions.Keys))
            throw new InvalidOperationException("Pinned Jellyfin media action inventory changed.");

        return targets;
    }

    private static void VerifyUnsecured(ControllerModel controller, ActionModel action)
    {
        var metadata = controller.Attributes.Concat(action.Attributes)
            .Concat(controller.Selectors.SelectMany(selector => selector.EndpointMetadata))
            .Concat(action.Selectors.SelectMany(selector => selector.EndpointMetadata));

        if (metadata.Any(entry => entry is IAuthorizeData or IAllowAnonymous))
            throw new InvalidOperationException("Pinned media action's authorization metadata changed.");
    }

    private static void VerifySelectors(ActionModel action, (string Template, string Verb)[] expected)
    {
        var actual = new HashSet<(string, string)>();
        foreach (var selector in action.Selectors)
        {
            var template = selector.AttributeRouteModel?.Template;
            var verbs = selector.ActionConstraints.OfType<HttpMethodActionConstraint>()
                .SelectMany(constraint => constraint.HttpMethods).ToArray();

            if (template is null || verbs.Length == 0)
                throw new InvalidOperationException("Protected media action has an unknown selector.");

            foreach (var verb in verbs)
                if (!actual.Add((template, verb)))
                    throw new InvalidOperationException("Protected media action has a duplicate selector.");
        }

        if (!actual.SetEquals(expected))
            throw new InvalidOperationException("Pinned media method-route selectors changed.");
    }
}
