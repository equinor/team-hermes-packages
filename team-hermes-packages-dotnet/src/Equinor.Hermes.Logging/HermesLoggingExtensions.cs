using Equinor.Hermes.Core;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;

namespace Equinor.Hermes.Logging;

public static class HermesLoggingExtensions
{
    public static IHermesServiceBuilder WithLogging(this IHermesServiceBuilder builder, Action<ILoggingBuilder>? configure = null)
    {
        ArgumentNullException.ThrowIfNull(builder);

        if (!builder.TryAddModule(HermesModule.Logging))
        {
            return builder;
        }

        builder.RequireModule(
            HermesModule.Configuration,
            "Call WithConfiguration<T>() before WithLogging().");

        builder.Services.AddLogging(logging =>
        {
            if (builder.Environment.IsDevelopment())
            {
                logging.SetMinimumLevel(LogLevel.Debug);
            }

            configure?.Invoke(logging);
        });

        return builder;
    }
}