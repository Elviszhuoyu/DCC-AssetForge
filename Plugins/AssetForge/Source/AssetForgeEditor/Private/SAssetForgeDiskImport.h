#pragma once

#include "CoreMinimal.h"
#include "Widgets/SCompoundWidget.h"

class FJsonObject;
class SBox;
class SWidget;

DECLARE_DELEGATE_RetVal_ThreeParams(TSharedPtr<FJsonObject>, FAssetForgeDiskAction,
    const FString&, const FString&, FString&);

class SAssetForgeDiskImport : public SCompoundWidget
{
public:
    SLATE_BEGIN_ARGS(SAssetForgeDiskImport) {}
        SLATE_EVENT(FAssetForgeDiskAction, OnAction)
    SLATE_END_ARGS()

    void Construct(const FArguments& InArgs);
    void Open();

private:
    void Rebuild();
    void Run(const FString& Action, const TSharedRef<FJsonObject>& Payload);
    void Run(const FString& Action);
    void Update(const FString& Action, const FString& Id, const FString& Key = FString(),
        const FString& Value = FString());
    void AddFiles(const TArray<FString>& Paths);
    FReply ChooseFiles();
    FReply BeginImport();
    FReply OpenReview();
    TSharedRef<SWidget> PresetMenu();
    TSharedRef<SWidget> TargetPicker();
    TSharedRef<SWidget> Overview();
    TSharedRef<SWidget> IssueCard(const TSharedPtr<FJsonObject>& Issue);

    FAssetForgeDiskAction OnAction;
    TSharedPtr<FJsonObject> View;
    TSharedPtr<SBox> Content;
    FString BridgeMessage;
    bool bImporting = false;
    bool bExpanded = false;
};
