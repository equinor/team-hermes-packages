using Azure.Extensions.AspNetCore.Configuration.Secrets;
using Azure.Identity;
using Azure.Security.KeyVault.Secrets;
using Equinor.Hermes.Core;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;

namespace Equinor.Hermes.Configuration;

public static class HermesConfigurationExtensions
{
    public static IHermesServiceBuilder WithConfiguration<T>(
        this IHermesServiceBuilder builder,
        Action<HermesConfigurationOptions>? configure = null)
        where T : class, new()
    {
        ArgumentNullException.ThrowIfNull(builder);

        builder.TryAddModule(HermesModule.Configuration);

        var options = new HermesConfigurationOptions();
        configure?.Invoke(options);

        ApplySources(builder, options);

        var sectionName = string.IsNullOrWhiteSpace(options.SectionName)
            ? typeof(T).Name
            : options.SectionName;

        var section = builder.Configuration.GetSection(sectionName);
        var settings = new T();

        if (section.Exists())
        {
            section.Bind(settings, options.ConfigureBinder ?? (_ => { }));
        }
        else if (options.Required)
        {
            throw new InvalidOperationException(
                $"Configuration section '{sectionName}' was not found for type '{typeof(T).FullName}'.");
        }
        else
        {
            builder.Warnings.Add($"Optional section '{sectionName}' was not found.");
        }

        builder.Services.AddSingleton(settings);
        builder.Properties[$"config:{typeof(T).FullName}"] = settings;

        return builder;
    }

    private static void ApplySources(IHermesServiceBuilder builder, HermesConfigurationOptions options)
    {
        if (builder.Configuration is not IConfigurationManager manager)
        {
            return;
        }

        foreach (var file in options.AdditionalJsonFiles.Where(x => !string.IsNullOrWhiteSpace(x)))
        {
            manager.AddJsonFile(file, optional: true, reloadOnChange: true);
        }

        if (!options.Azure.Enabled)
        {
            return;
        }

        var credential = options.Azure.Credential ?? new DefaultAzureCredential();

        var appConfigEndpoints = options.Azure.AppConfigurationEndpoints
            .Concat(ReadArray(manager, options.Azure.AppConfigEndpointsKey))
            .Concat(ReadSingle(manager, options.Azure.AppConfigEndpointKey))
            .Where(x => !string.IsNullOrWhiteSpace(x))
            .Distinct(StringComparer.OrdinalIgnoreCase);

        foreach (var endpoint in appConfigEndpoints)
        {
            manager.AddAzureAppConfiguration(x => x.Connect(new Uri(endpoint), credential));
        }

        var keyVaultUris = options.Azure.KeyVaultUris
            .Concat(ReadArray(manager, options.Azure.KeyVaultUrisKey))
            .Concat(ReadSingle(manager, options.Azure.KeyVaultUriKey))
            .Where(x => !string.IsNullOrWhiteSpace(x))
            .Distinct(StringComparer.OrdinalIgnoreCase);

        foreach (var uri in keyVaultUris)
        {
            var client = new SecretClient(new Uri(uri), credential);
            manager.AddAzureKeyVault(client, new KeyVaultSecretManager());
        }
    }

    private static IEnumerable<string> ReadArray(IConfiguration config, string key) =>
        config.GetSection(key).Get<string[]>() ?? [];

    private static IEnumerable<string> ReadSingle(IConfiguration config, string key)
    {
        var value = config[key];
        return string.IsNullOrWhiteSpace(value) ? Array.Empty<string>() : new[] { value.Trim() };
    }
}