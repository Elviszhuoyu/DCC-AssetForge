#pragma once

#include "Kismet/BlueprintFunctionLibrary.h"
#include "AssetForgeDiskImportCommit.generated.h"

UCLASS()
class UAssetForgeDiskImportCommit : public UBlueprintFunctionLibrary
{
    GENERATED_BODY()

public:
    UFUNCTION(BlueprintCallable, Category="AssetForge|Disk Import")
    static FString CheckTarget(const FString& Target);

    UFUNCTION(BlueprintCallable, Category="AssetForge|Disk Import")
    static FString Publish(const FString& Target, const TArray<UObject*>& Assets);

    UFUNCTION(BlueprintCallable, Category="AssetForge|Disk Import")
    static bool Discard(const FString& Target, const TArray<UObject*>& Assets,
                        const TArray<FString>& AttemptedPackages);
};
