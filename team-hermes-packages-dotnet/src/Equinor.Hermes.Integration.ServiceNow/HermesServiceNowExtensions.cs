using Equinor.Hermes.Core;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;

namespace Equinor.Hermes.Integration.ServiceNow;

public sealed class ServiceNowModule;

public sealed class ServiceNowOptions
{
    public string BaseUrl { get; init; } = string.Empty;
    public string Token { get; init; } = string.Empty;
}

public static class HermesServiceNowExtensions
{
    public static IHermesServiceBuilder WithServiceNowIntegration(this IHermesServiceBuilder builder, string sectionName = "ServiceNow")
    {
        ArgumentNullException.ThrowIfNull(builder);

        if (!builder.TryAddModule(HermesModule.ServiceNowIntegration))
        {
            return builder; // already enabled
        }

        var options = builder.Configuration.GetSection(sectionName).Get<ServiceNowOptions>();
        if (options is null)
        {
            builder.Warnings.Add($"Section '{sectionName}' is missing. ServiceNow integration not configured.");
            return builder;
        }

        builder.Services.AddSingleton(options);
        // register client(s)...

        return builder;
    }
}