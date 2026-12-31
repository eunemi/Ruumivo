import { useState } from "react";
import {
  Modal,
  Pressable,
  ScrollView,
  Switch,
  TextInput,
  View,
  type TextInputProps,
} from "react-native";
import { useTheme } from "../../theme/useTheme";
import { AppIcon, AppText } from "./foundation";

export interface FormFieldLabelProps {
  readonly label: string;
  readonly required?: boolean;
}

export function FormFieldLabel({ label, required = false }: FormFieldLabelProps) {
  return (
    <AppText variant="label" color="foreground">
      {label}
      {required ? " *" : ""}
    </AppText>
  );
}

export interface FormErrorMessageProps {
  readonly message?: string | null;
}

export function FormErrorMessage({ message }: FormErrorMessageProps) {
  if (!message) {
    return null;
  }
  return (
    <AppText accessibilityRole="alert" variant="caption" color="error">
      {message}
    </AppText>
  );
}

export interface TextInputFieldProps extends Omit<TextInputProps, "style"> {
  readonly label: string;
  readonly helperText?: string;
  readonly error?: string | null;
  readonly required?: boolean;
}

export function TextInputField({
  label,
  helperText,
  error,
  required = false,
  editable = true,
  ...rest
}: TextInputFieldProps) {
  const { theme, minTouchTarget } = useTheme();
  const [focused, setFocused] = useState(false);

  return (
    <View style={{ gap: theme.spacing.xs }}>
      <FormFieldLabel label={label} required={required} />
      <TextInput
        editable={editable}
        placeholderTextColor={theme.colors.mutedForeground}
        onFocus={(e) => {
          setFocused(true);
          rest.onFocus?.(e);
        }}
        onBlur={(e) => {
          setFocused(false);
          rest.onBlur?.(e);
        }}
        accessibilityLabel={label}
        style={{
          minHeight: minTouchTarget,
          borderRadius: theme.radius.md,
          borderWidth: focused || error ? theme.layout.borderWidthFocus : theme.layout.borderWidth,
          borderColor: error
            ? theme.colors.error
            : focused
              ? theme.colors.focus
              : theme.colors.borderStrong,
          backgroundColor: editable
            ? theme.colors.surface
            : theme.colors.disabledBackground,
          color: editable
            ? theme.colors.foreground
            : theme.colors.disabledForeground,
          paddingHorizontal: theme.spacing.md,
          paddingVertical: theme.spacing.sm,
          fontSize: theme.typography.body.fontSize,
        }}
        {...rest}
      />
      {error ? (
        <FormErrorMessage message={error} />
      ) : helperText ? (
        <AppText variant="caption" color="mutedForeground">
          {helperText}
        </AppText>
      ) : null}
    </View>
  );
}

export function PasswordInputField(
  props: Omit<TextInputFieldProps, "secureTextEntry">,
) {
  const { theme, minTouchTarget } = useTheme();
  const [visible, setVisible] = useState(false);
  return (
    <View style={{ gap: theme.spacing.xs }}>
      <TextInputField
        {...props}
        secureTextEntry={!visible}
        autoCapitalize="none"
        autoCorrect={false}
      />
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={visible ? "Hide password" : "Show password"}
        onPress={() => setVisible((prev) => !prev)}
        style={{
          minHeight: minTouchTarget,
          alignSelf: "flex-start",
          flexDirection: "row",
          alignItems: "center",
          gap: theme.spacing.xs,
        }}
      >
        <AppIcon name={visible ? "eye-off" : "eye"} size="sm" color="primary" />
        <AppText variant="caption" color="primary">
          {visible ? "Hide password" : "Show password"}
        </AppText>
      </Pressable>
    </View>
  );
}

export interface SearchInputProps {
  readonly value: string;
  readonly onChangeText: (text: string) => void;
  readonly placeholder?: string;
  readonly label?: string;
}

export function SearchInput({
  value,
  onChangeText,
  placeholder = "Search furniture...",
  label = "Search",
}: SearchInputProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <View
      style={{
        minHeight: minTouchTarget,
        borderRadius: theme.radius.pill,
        borderWidth: theme.layout.borderWidth,
        borderColor: theme.colors.borderStrong,
        backgroundColor: theme.colors.surface,
        paddingHorizontal: theme.spacing.md,
        flexDirection: "row",
        alignItems: "center",
        gap: theme.spacing.sm,
      }}
    >
      <AppIcon name="search" size="sm" color="mutedForeground" />
      <TextInput
        accessibilityRole="search"
        accessibilityLabel={label}
        value={value}
        onChangeText={onChangeText}
        placeholder={placeholder}
        placeholderTextColor={theme.colors.mutedForeground}
        returnKeyType="search"
        style={{
          flex: 1,
          minHeight: minTouchTarget,
          color: theme.colors.foreground,
          fontSize: theme.typography.body.fontSize,
        }}
      />
      {value.length > 0 ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Clear search"
          onPress={() => onChangeText("")}
          style={{
            minWidth: minTouchTarget,
            minHeight: minTouchTarget,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <AppIcon name="close" size="sm" color="mutedForeground" />
        </Pressable>
      ) : null}
    </View>
  );
}

export interface TextAreaFieldProps extends TextInputFieldProps {
  readonly numberOfLines?: number;
}

export function TextAreaField({ numberOfLines = 4, ...props }: TextAreaFieldProps) {
  return (
    <TextInputField
      multiline
      numberOfLines={numberOfLines}
      textAlignVertical="top"
      {...props}
    />
  );
}

export interface CheckboxProps {
  readonly label: string;
  readonly checked: boolean;
  readonly onChange: (checked: boolean) => void;
  readonly disabled?: boolean;
}

export function Checkbox({
  label,
  checked,
  onChange,
  disabled = false,
}: CheckboxProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked, disabled }}
      disabled={disabled}
      onPress={() => onChange(!checked)}
      style={{
        minHeight: minTouchTarget,
        flexDirection: "row",
        alignItems: "center",
        gap: theme.spacing.md,
      }}
    >
      <View
        style={{
          width: 22,
          height: 22,
          borderRadius: theme.radius.xs,
          borderWidth: theme.layout.borderWidthFocus,
          borderColor: checked ? theme.colors.primary : theme.colors.borderStrong,
          backgroundColor: checked ? theme.colors.primary : theme.colors.surface,
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        {checked ? <AppIcon name="check" size="sm" color="primaryForeground" /> : null}
      </View>
      <AppText
        variant="body"
        color={disabled ? "disabledForeground" : "foreground"}
        style={{ flex: 1 }}
      >
        {label}
      </AppText>
    </Pressable>
  );
}

export interface RadioOption<T extends string> {
  readonly value: T;
  readonly label: string;
  readonly description?: string;
}

export interface RadioGroupProps<T extends string> {
  readonly label: string;
  readonly options: ReadonlyArray<RadioOption<T>>;
  readonly value: T;
  readonly onChange: (value: T) => void;
}

export function RadioGroup<T extends string>({
  label,
  options,
  value,
  onChange,
}: RadioGroupProps<T>) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <View accessibilityRole="radiogroup" style={{ gap: theme.spacing.sm }}>
      <FormFieldLabel label={label} />
      {options.map((opt) => {
        const selected = opt.value === value;
        return (
          <Pressable
            key={opt.value}
            accessibilityRole="radio"
            accessibilityState={{ selected }}
            onPress={() => onChange(opt.value)}
            style={{
              minHeight: minTouchTarget,
              padding: theme.spacing.md,
              borderRadius: theme.radius.md,
              borderWidth: selected ? theme.layout.borderWidthFocus : theme.layout.borderWidth,
              borderColor: selected ? theme.colors.primary : theme.colors.border,
              backgroundColor: selected
                ? theme.colors.backgroundSecondary
                : theme.colors.surface,
              flexDirection: "row",
              alignItems: "center",
              gap: theme.spacing.md,
            }}
          >
            <View
              style={{
                width: 20,
                height: 20,
                borderRadius: theme.radius.pill,
                borderWidth: theme.layout.borderWidthFocus,
                borderColor: selected
                  ? theme.colors.primary
                  : theme.colors.borderStrong,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              {selected ? (
                <View
                  style={{
                    width: 10,
                    height: 10,
                    borderRadius: theme.radius.pill,
                    backgroundColor: theme.colors.primary,
                  }}
                />
              ) : null}
            </View>
            <View style={{ flex: 1, gap: 2 }}>
              <AppText variant="body">{opt.label}</AppText>
              {opt.description ? (
                <AppText variant="caption" color="mutedForeground">
                  {opt.description}
                </AppText>
              ) : null}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

export interface SwitchFieldProps {
  readonly label: string;
  readonly description?: string;
  readonly value: boolean;
  readonly onValueChange: (next: boolean) => void;
  readonly disabled?: boolean;
}

export function SwitchField({
  label,
  description,
  value,
  onValueChange,
  disabled = false,
}: SwitchFieldProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <View
      style={{
        minHeight: minTouchTarget,
        flexDirection: "row",
        alignItems: "center",
        justifyContent: "space-between",
        gap: theme.spacing.md,
      }}
    >
      <View style={{ flex: 1, gap: 2 }}>
        <AppText variant="body" color={disabled ? "disabledForeground" : "foreground"}>
          {label}
        </AppText>
        {description ? (
          <AppText variant="caption" color="mutedForeground">
            {description}
          </AppText>
        ) : null}
      </View>
      <Switch
        accessibilityLabel={label}
        value={value}
        onValueChange={onValueChange}
        disabled={disabled}
        trackColor={{
          false: theme.colors.muted,
          true: theme.colors.primary,
        }}
        thumbColor={theme.colors.surface}
      />
    </View>
  );
}

export interface SelectOption<T extends string> {
  readonly value: T;
  readonly label: string;
}

export interface SelectFieldProps<T extends string> {
  readonly label: string;
  readonly options: ReadonlyArray<SelectOption<T>>;
  readonly value: T | null;
  readonly placeholder?: string;
  readonly onSelect: (value: T) => void;
}

export function SelectField<T extends string>({
  label,
  options,
  value,
  placeholder = "Select an option",
  onSelect,
}: SelectFieldProps<T>) {
  const { theme, minTouchTarget } = useTheme();
  const [open, setOpen] = useState(false);
  const selectedLabel = options.find((o) => o.value === value)?.label ?? null;

  return (
    <View style={{ gap: theme.spacing.xs }}>
      <FormFieldLabel label={label} />
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${label}: ${selectedLabel ?? placeholder}`}
        onPress={() => setOpen(true)}
        style={{
          minHeight: minTouchTarget,
          borderRadius: theme.radius.md,
          borderWidth: theme.layout.borderWidth,
          borderColor: theme.colors.borderStrong,
          backgroundColor: theme.colors.surface,
          paddingHorizontal: theme.spacing.md,
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <AppText
          variant="body"
          color={selectedLabel ? "foreground" : "mutedForeground"}
        >
          {selectedLabel ?? placeholder}
        </AppText>
        <AppIcon name="chevron-down" size="sm" color="mutedForeground" />
      </Pressable>

      <Modal
        transparent
        visible={open}
        animationType="fade"
        onRequestClose={() => setOpen(false)}
      >
        <Pressable
          onPress={() => setOpen(false)}
          style={{
            flex: 1,
            backgroundColor: theme.colors.overlay,
            justifyContent: "center",
            padding: theme.spacing.xl,
          }}
        >
          <View
            style={{
              backgroundColor: theme.colors.surfaceElevated,
              borderRadius: theme.radius.lg,
              padding: theme.spacing.lg,
              maxHeight: "70%",
              gap: theme.spacing.sm,
            }}
          >
            <AppText variant="h3">{label}</AppText>
            <ScrollView>
              {options.map((opt) => (
                <Pressable
                  key={opt.value}
                  accessibilityRole="button"
                  onPress={() => {
                    onSelect(opt.value);
                    setOpen(false);
                  }}
                  style={{
                    minHeight: minTouchTarget,
                    justifyContent: "center",
                    paddingHorizontal: theme.spacing.sm,
                    borderRadius: theme.radius.sm,
                    backgroundColor:
                      opt.value === value
                        ? theme.colors.backgroundSecondary
                        : "transparent",
                  }}
                >
                  <AppText variant="body">{opt.label}</AppText>
                </Pressable>
              ))}
            </ScrollView>
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}
