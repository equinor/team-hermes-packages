using Microsoft.Extensions.Configuration;

namespace Equinor.Hermes.Configuration.Providers;

public class ConfigurationProviderContext
{
    public IConfigurationManager ConfigurationManager { get; }
    public IList<string> Warnings { get; }

    public ConfigurationProviderContext(IConfigurationManager configurationManager, IList<string> warnings)
    {
        ConfigurationManager = configurationManager ?? throw new ArgumentNullException(nameof(configurationManager));
        Warnings = warnings ?? throw new ArgumentNullException(nameof(warnings));
    }

}

