using Equinor.Hermes.Configuration.Providers;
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

        EnsureDefaultSources(options);
        ApplySources(builder, options);

        var sectionNames = ResolveSectionNames<T>(options).ToArray();
        var settings = new T();

        // 1) Bind root first -> supports keys without section (e.g. AzureSqlConnectionString)
        builder.Configuration.Bind(settings);

        // 2) Bind section(s) after -> section values override root values
        var anySectionFound = false;

        foreach (var sectionName in sectionNames)
        {
            var section = builder.Configuration.GetSection(sectionName);
            if (!section.Exists())
            {
                continue;
            }

            section.Bind(settings);
            anySectionFound = true;
        }

        if (!anySectionFound && options.Required)
        {
            throw new InvalidOperationException(
                $"None of the configuration sections [{string.Join(", ", sectionNames)}] were found for type '{typeof(T).FullName}'.");
        }

        if (!anySectionFound)
        {
            builder.Warnings.Add(
                $"Optional configuration sections [{string.Join(", ", sectionNames)}] were not found. Root keys were still considered.");
        }

        builder.Services.AddSingleton(settings);
        builder.Properties[$"config:{typeof(T).FullName}"] = settings;

        return builder;
    }

    private static void EnsureDefaultSources(HermesConfigurationOptions options)
    {
        if (options.Providers.Count == 0)
        {
            options.Providers.Add(new AppSettingsConfigProvider
            {
                FileName = "appsettings.json",
                Optional = true,
                ReloadOnChange = true
            });
        }
    }

    private static IEnumerable<string> ResolveSectionNames<T>(HermesConfigurationOptions options)
    {
        var sections = options.Providers
            .OfType<ISectionConfigProvider>()
            .Where(s => s.Enabled && !string.IsNullOrWhiteSpace(s.SectionName))
            .Select(s => s.SectionName!.Trim())
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();

        if (sections.Count == 0)
        {
            sections.Add(typeof(T).Name);
        }

        return sections;
    }

    private static void ApplySources(IHermesServiceBuilder builder, HermesConfigurationOptions options)
    {
        if (builder.Configuration is not IConfigurationManager manager)
        {
            throw new InvalidOperationException(
                "Custom sources require IConfigurationManager (mutable configuration).");
        }

        var context = new ConfigurationProviderContext(manager, builder.Warnings);

        foreach (var source in options.Providers.Where(s => s.Enabled))
        {
            source.Apply(context);
        }
    }
}