using System.Text;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace Equinor.Hermes.Core;

public interface IHermesServiceBuilder
{
    IServiceCollection Services { get; }
    IConfiguration Configuration { get; }
    IHostEnvironment Environment { get; }

    IDictionary<string, object> Properties { get; }
    ISet<HermesModule> EnabledModules { get; }
    IList<string> Warnings { get; }

    IServiceCollection Build(bool throwOnWarnings = false);
}

public sealed class HermesServiceBuilder : IHermesServiceBuilder
{
    public HermesServiceBuilder(IServiceCollection services, IConfiguration configuration, IHostEnvironment environment)
    {
        Services = services ?? throw new ArgumentNullException(nameof(services));
        Configuration = configuration ?? throw new ArgumentNullException(nameof(configuration));
        Environment = environment ?? throw new ArgumentNullException(nameof(environment));
    }

    public IServiceCollection Services { get; }
    public IConfiguration Configuration { get; }
    public IHostEnvironment Environment { get; }

    public IDictionary<string, object> Properties { get; } = new Dictionary<string, object>();
    public ISet<HermesModule> EnabledModules { get; } = new HashSet<HermesModule>();
    public IList<string> Warnings { get; } = new List<string>();

    public IServiceCollection Build(bool throwOnWarnings = false)
    {
        if (throwOnWarnings && Warnings.Count > 0)
        {
            var sb = new StringBuilder("Hermes configuration warnings:");
            foreach (var warning in Warnings)
            {
                sb.AppendLine().Append("- ").Append(warning);
            }

            throw new InvalidOperationException(sb.ToString());
        }

        return Services;
    }
}

public static class HermesServiceCollectionExtensions
{
    public static IHermesServiceBuilder AddHermes(
        this IServiceCollection services,
        IConfiguration configuration,
        IHostEnvironment environment)
    {
        ArgumentNullException.ThrowIfNull(services);
        return new HermesServiceBuilder(services, configuration, environment);
    }
}