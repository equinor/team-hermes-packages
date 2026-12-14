namespace Equinor.Hermes.Core;

public static class HermesModuleExtensions
{
    public static bool TryAddModule(this IHermesServiceBuilder builder, HermesModule module)
    {
        ArgumentNullException.ThrowIfNull(builder);
        return builder.EnabledModules.Add(module);
    }

    public static bool HasModule(this IHermesServiceBuilder builder, HermesModule module)
    {
        ArgumentNullException.ThrowIfNull(builder);
        return builder.EnabledModules.Contains(module);
    }

    public static void RequireModule(this IHermesServiceBuilder builder, HermesModule module, string reason)
    {
        ArgumentNullException.ThrowIfNull(builder);

        if (!builder.HasModule(module))
        {
            throw new InvalidOperationException($"Required module '{module}' is missing. {reason}");
        }
    }
}