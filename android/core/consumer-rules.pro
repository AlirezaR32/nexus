# Keep kotlinx.serialization generated serializers.
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.**
-keepclassmembers class kotlinx.serialization.json.** { *** Companion; }
-keepclasseswithmembers class kotlinx.serialization.json.** { kotlinx.serialization.KSerializer serializer(...); }
-keep,includedescriptorclasses class io.nexus.cinema.core.**$$serializer { *; }
-keepclassmembers class io.nexus.cinema.core.** { *** Companion; }
-keepclasseswithmembers class io.nexus.cinema.core.** { kotlinx.serialization.KSerializer serializer(...); }
