from django.db.models import Avg, Prefetch
from rest_framework import serializers

from apps.authentication.models import ProfessionalProfile, ProfessionalWorkPhoto
from apps.authentication.validators import uploaded_file_error
from .models import HomeZone, ProfessionalTrade, Specialty, TradeCategory


class ProfessionalResultSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    first_name = serializers.SerializerMethodField()
    last_name = serializers.SerializerMethodField()
    specialties = serializers.SerializerMethodField()
    categories = serializers.SerializerMethodField()
    profile_photo = serializers.SerializerMethodField()
    commune = serializers.SerializerMethodField()
    bio = serializers.CharField(read_only=True)
    coverage = serializers.SerializerMethodField()
    work_days = serializers.SerializerMethodField()
    work_start = serializers.SerializerMethodField()
    work_end = serializers.SerializerMethodField()
    trades = serializers.SerializerMethodField()
    work_photos = serializers.SerializerMethodField()
    certifications = serializers.SerializerMethodField()
    rut = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()
    years_experience = serializers.SerializerMethodField()
    rating_count = serializers.SerializerMethodField()
    accepts_urgent = serializers.BooleanField(source='offers_urgent', read_only=True)

    class Meta:
        model = ProfessionalProfile
        fields = ('id', 'name', 'first_name', 'last_name', 'specialties', 'categories', 'visit_fee', 'rating_avg',
                  'rating_count', 'verification_status', 'trades', 'work_photos', 'certifications', 'profile_photo', 'commune', 'bio',
                  'coverage', 'work_days', 'work_start', 'work_end', 'years_experience', 'rut', 'address',
                  'accepts_urgent')

    def get_name(self, obj):
        return obj.user.get_full_name() if self._can_see_profile(obj) else None

    def get_first_name(self, obj):
        return obj.user.first_name if self._can_see_profile(obj) else None

    def get_last_name(self, obj):
        return obj.user.last_name if self._can_see_profile(obj) else None

    def get_specialties(self, obj):
        category_ids = obj.trades.filter(
            is_active=True,
            category__is_active=True,
        ).values_list('category_id', flat=True)
        return list(obj.specialties.filter(category_id__in=category_ids).values_list('name', flat=True))

    def get_categories(self, obj):
        category_ids = obj.trades.filter(
            is_active=True,
            category__is_active=True,
        ).values_list('category_id', flat=True)
        return list(
            obj.specialties.filter(category_id__in=category_ids)
            .values_list('category__name', flat=True)
            .distinct()
        )

    def get_trades(self, obj):
        request = self.context.get('request')
        return [
            {
                'id': trade.id,
                'category_id': trade.category_id,
                'category': trade.category.name,
                'years_experience': trade.years_experience,
                'description': trade.description,
                'certification': self._file_url(trade.certification, request),
                'specialties': list(obj.specialties.filter(category=trade.category).values('id', 'name')),
                'rating_avg': self._trade_rating_average(trade),
                'rating_count': sum(rating.is_visible for rating in trade.ratings.all()),
            }
            for trade in obj.trades.filter(is_active=True).select_related('category').prefetch_related(
                Prefetch(
                    'ratings',
                    queryset=self._professional_ratings_queryset(obj),
                )
            )
        ]

    def get_work_photos(self, obj):
        return ProfessionalWorkPhotoSerializer(
            obj.work_photos.all(),
            many=True,
            context=self.context,
        ).data

    def get_certifications(self, obj):
        """Certificaciones que subió el profesional, visibles en su perfil público:
        la general del perfil y la de cada oficio activo."""
        request = self.context.get('request')
        items = []
        if obj.certifications:
            items.append({
                'trade_id': None,
                'category': None,
                'url': self._file_url(obj.certifications, request),
                'verified': None,
            })
        for trade in obj.trades.filter(is_active=True, category__is_active=True).select_related('category'):
            if trade.certification:
                items.append({
                    'trade_id': trade.id,
                    'category': trade.category.name,
                    'url': self._file_url(trade.certification, request),
                    'verified': trade.certification_verified,
                })
        return items

    def get_profile_photo(self, obj):
        if not self._can_see_profile(obj) or not obj.user.profile_photo:
            return None
        return self._file_url(obj.user.profile_photo, self.context.get('request'))

    def get_coverage(self, obj):
        return obj.coverage_communes if self._can_see_profile(obj) else []

    def get_commune(self, obj):
        return obj.user.commune if self._is_admin() else None

    def get_work_days(self, obj):
        return obj.work_days if self._can_see_profile(obj) else []

    def get_work_start(self, obj):
        return obj.work_start if self._can_see_profile(obj) else None

    def get_work_end(self, obj):
        return obj.work_end if self._can_see_profile(obj) else None

    def get_years_experience(self, obj):
        return max(
            obj.trades.filter(is_active=True).values_list('years_experience', flat=True),
            default=0,
        )

    def get_rating_count(self, obj):
        return obj.user.ratings_received.filter(
            target=obj.user,
            trade__isnull=False,
            is_visible=True,
        ).count()

    def _professional_ratings_queryset(self, profile):
        from apps.visits.models import Rating
        return Rating.objects.filter(
            target=profile.user,
            trade__isnull=False,
            is_visible=True,
        ).select_related('author')

    @staticmethod
    def _trade_rating_average(trade):
        ratings = list(trade.ratings.all())
        if not ratings:
            return 0
        return round(sum(
            (rating.quality + rating.punctuality + rating.treatment) / 3
            for rating in ratings
        ) / len(ratings), 2)

    @staticmethod
    def _file_url(field, request):
        if not field:
            return None
        url = field.url
        return request.build_absolute_uri(url) if request else url

    def _is_admin(self):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and request.user.role == request.user.Role.ADMIN)

    def _is_authenticated_client_or_admin(self):
        request = self.context.get('request')
        return bool(
            request
            and request.user.is_authenticated
            and request.user.role in (request.user.Role.CLIENT, request.user.Role.ADMIN)
        )

    def _can_see_identity(self):
        return self._is_authenticated_client_or_admin()

    def _is_owner(self, obj):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and request.user.pk == obj.user_id)

    def _can_see_profile(self, obj):
        """Nombre, foto, cobertura y horario: los ven clientes y administradores con sesión
        y el propio profesional (su vista pública); los visitantes y otros profesionales no."""
        return self._is_authenticated_client_or_admin() or self._is_owner(obj)

    def get_rut(self, obj):
        return obj.rut if self._is_admin() else None

    def get_address(self, obj):
        return obj.user.address if self._is_admin() else None

    def to_representation(self, instance):
        """Los visitantes (y otros profesionales) solo ven lo básico para decidir registrarse:
        oficios, especialidades, años de experiencia, calificación promedio y si atiende
        urgencias. Presentación, tarifa, fotos de trabajos, certificaciones y comentarios
        quedan para clientes y administradores con sesión."""
        data = super().to_representation(instance)
        if self._can_see_profile(instance):
            return data
        data['bio'] = ''
        data['visit_fee'] = None
        data['work_photos'] = []
        data['certifications'] = []
        for trade in data.get('trades') or []:
            trade['certification'] = None
            trade['description'] = ''
        if 'opinions' in data:
            data['opinions'] = []
        return data


class ProfessionalDetailSerializer(ProfessionalResultSerializer):
    opinions = serializers.SerializerMethodField()

    class Meta(ProfessionalResultSerializer.Meta):
        fields = ProfessionalResultSerializer.Meta.fields + ('opinions',)

    def get_opinions(self, obj):
        from apps.visits.models import Rating
        return [{
            'quality': rating.quality,
            'punctuality': rating.punctuality,
            'treatment': rating.treatment,
            'comment': rating.comment,
            'created_at': rating.created_at,
            'author_name': (
                f"{rating.author.first_name} {rating.author.last_name[:1]}."
                if self._can_see_identity() else None
            ),
            'category': rating.trade.category.name if rating.trade_id else None,
        } for rating in Rating.objects.filter(target=obj.user, is_visible=True).select_related(
            'author'
        ).select_related('trade__category').order_by('-created_at')]


class HomeZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = HomeZone
        fields = ('id', 'name')


class CategorySerializer(serializers.ModelSerializer):
    home_zones = HomeZoneSerializer(many=True, read_only=True)
    class Meta:
        model = TradeCategory
        fields = ('id', 'name', 'keywords', 'home_zones')


class SpecialtySerializer(serializers.ModelSerializer):
    class Meta:
        model = Specialty
        fields = ('id', 'name', 'category_id')


class TradeSerializer(serializers.ModelSerializer):
    specialties = serializers.PrimaryKeyRelatedField(many=True, queryset=Specialty.objects.filter(category__is_active=True), required=False, write_only=True)
    category_id = serializers.PrimaryKeyRelatedField(source='category', queryset=TradeCategory.objects.filter(is_active=True))

    class Meta:
        model = ProfessionalTrade
        fields = ('id', 'category_id', 'years_experience', 'description', 'certification',
                  'certification_verified', 'is_active', 'specialties')
        read_only_fields = ('id', 'certification_verified')

    def validate(self, attrs):
        category = attrs.get('category', self.instance.category if self.instance else None)
        specialties = attrs.get('specialties')
        if specialties is not None and category and any(
            specialty.category_id != category.pk for specialty in specialties
        ):
            raise serializers.ValidationError({
                'specialties': 'Todas las especialidades deben pertenecer al oficio seleccionado.'
            })
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['specialties'] = list(
            instance.professional.specialties.filter(category=instance.category).values('id', 'name')
        )
        return data

    def validate_certification(self, value):
        if value:
            error = uploaded_file_error(
                value,
                {'pdf': 'PDF', 'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG'},
            )
            if error:
                raise serializers.ValidationError(error)
        return value

    def create(self, validated_data):
        specialties = validated_data.pop('specialties', [])
        trade = ProfessionalTrade.objects.create(professional=self.context['professional'], **validated_data)
        self.context['professional'].specialties.add(*specialties)
        return trade

    def update(self, instance, validated_data):
        specialties = validated_data.pop('specialties', None)
        previous_category = instance.category
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()
        if specialties is not None:
            instance.professional.specialties.remove(
                *instance.professional.specialties.filter(
                    category_id__in={previous_category.pk, instance.category_id}
                )
            )
            instance.professional.specialties.add(*specialties)
        elif previous_category.pk != instance.category_id:
            instance.professional.specialties.remove(
                *instance.professional.specialties.filter(category=previous_category)
            )
        return instance


class ProfessionalWorkPhotoSerializer(serializers.ModelSerializer):
    image = serializers.FileField()

    class Meta:
        model = ProfessionalWorkPhoto
        fields = ('id', 'image', 'created_at')
        read_only_fields = ('id', 'created_at')

    def validate_image(self, value):
        error = uploaded_file_error(
            value,
            {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG'},
        )
        if error:
            raise serializers.ValidationError(
                'La foto debe ser JPG o PNG y no superar 5 MB. ' + error
            )
        return value